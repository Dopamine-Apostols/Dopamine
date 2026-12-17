/* DopamineBH macOS ScreenCaptureKit frame-diff & monotonic timestamp helper. */
#import <Cocoa/Cocoa.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreVideo/CoreVideo.h>
#import <ImageIO/ImageIO.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <math.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static volatile sig_atomic_t g_stop = 0;
static void on_sig(int sig) { (void)sig; g_stop = 1; }

@interface ScDiffDelegate : NSObject <SCStreamOutput, SCStreamDelegate>
@property (nonatomic, assign) FILE *csv;
@property (nonatomic, assign) BOOL useRoi;
@property (nonatomic, assign) int roiX, roiY, roiW, roiH;
@property (nonatomic, copy) NSString *savePngPath;
@property (nonatomic, assign) int frameCount;
@property (nonatomic, assign) BOOL printedReady;
@property (nonatomic, assign) uint8_t *prevBuf;
@property (nonatomic, assign) size_t prevBufSize;
@property (nonatomic, assign) int prevW, prevH;
@end

@implementation ScDiffDelegate

- (void)dealloc {
    if (self.prevBuf) {
        free(self.prevBuf);
        self.prevBuf = NULL;
    }
}

- (void)stream:(SCStream *)stream didStopWithError:(NSError *)error {
    (void)stream;
    if (error) {
        fprintf(stderr, "SCStream stopped with error: %s\n", error.localizedDescription.UTF8String);
    }
    g_stop = 1;
}

- (void)savePixelBuffer:(CVPixelBufferRef)pb toPng:(NSString *)path {
    size_t w = CVPixelBufferGetWidth(pb);
    size_t h = CVPixelBufferGetHeight(pb);
    size_t bpr = CVPixelBufferGetBytesPerRow(pb);
    void *base = CVPixelBufferGetBaseAddress(pb);
    if (!base || w == 0 || h == 0) return;

    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    CGContextRef ctx = CGBitmapContextCreate(
        base, w, h, 8, bpr, cs,
        kCGBitmapByteOrder32Little | kCGImageAlphaPremultipliedFirst);
    CGColorSpaceRelease(cs);
    if (!ctx) return;
    CGImageRef img = CGBitmapContextCreateImage(ctx);
    CGContextRelease(ctx);
    if (!img) return;

    NSURL *url = [NSURL fileURLWithPath:path];
    CGImageDestinationRef dst = CGImageDestinationCreateWithURL(
        (__bridge CFURLRef)url, (__bridge CFStringRef)UTTypePNG.identifier, 1, NULL);
    if (dst) {
        CGImageDestinationAddImage(dst, img, NULL);
        CGImageDestinationFinalize(dst);
        CFRelease(dst);
    }
    CGImageRelease(img);
}

- (void)stream:(SCStream *)stream
    didOutputSampleBuffer:(CMSampleBufferRef)sampleBuffer
                   ofType:(SCStreamOutputType)type {
    (void)stream;
    if (g_stop || type != SCStreamOutputTypeScreen) return;

    CFArrayRef attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, false);
    if (attachments && CFArrayGetCount(attachments) > 0) {
        CFDictionaryRef att = CFArrayGetValueAtIndex(attachments, 0);
        CFNumberRef statusNum = CFDictionaryGetValue(att, SCStreamFrameInfoStatus);
        if (statusNum) {
            NSInteger status = 0;
            CFNumberGetValue(statusNum, kCFNumberNSIntegerType, &status);
            if (status != SCFrameStatusComplete) return;
        }
    }

    CVImageBufferRef pb = CMSampleBufferGetImageBuffer(sampleBuffer);
    if (!pb) return;

    uint64_t nowMono = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    CMTime hostNow = CMClockGetTime(CMClockGetHostTimeClock());
    CMTime pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer);
    double deltaS = CMTimeGetSeconds(CMTimeSubtract(hostNow, pts));
    uint64_t frameMonoNs = (isfinite(deltaS) && deltaS >= 0.0 && deltaS < 1.0)
                               ? (nowMono - (uint64_t)(deltaS * 1e9))
                               : nowMono;
    double frameUs = (double)frameMonoNs / 1000.0;

    CVPixelBufferLockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
    int w = (int)CVPixelBufferGetWidth(pb);
    int h = (int)CVPixelBufferGetHeight(pb);
    size_t bpr = CVPixelBufferGetBytesPerRow(pb);
    const uint8_t *base = (const uint8_t *)CVPixelBufferGetBaseAddress(pb);

    if (!self.printedReady) {
        self.printedReady = YES;
        printf("READY %d %d\n", w, h);
        fflush(stdout);
    }

    self.frameCount += 1;
    if (self.savePngPath && self.frameCount == 10) {
        [self savePixelBuffer:pb toPng:self.savePngPath];
    }

    int rx = self.useRoi ? self.roiX : 0;
    int ry = self.useRoi ? self.roiY : 0;
    int rw = self.useRoi ? self.roiW : w;
    int rh = self.useRoi ? self.roiH : h;
    if (rx < 0) rx = 0;
    if (ry < 0) ry = 0;
    if (rx + rw > w) rw = w - rx;
    if (ry + rh > h) rh = h - ry;

    if (rw > 0 && rh > 0 && base) {
        size_t need = (size_t)rw * (size_t)rh * 3;
        if (!self.prevBuf || self.prevW != rw || self.prevH != rh) {
            free(self.prevBuf);
            self.prevBuf = (uint8_t *)malloc(need);
            if (!self.prevBuf) {
                self.prevBufSize = 0;
                self.prevW = 0;
                self.prevH = 0;
                CVPixelBufferUnlockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
                return;
            }
            self.prevBufSize = need;
            self.prevW = rw;
            self.prevH = rh;
            for (int y = 0; y < rh; y++) {
                const uint8_t *row = base + (size_t)(ry + y) * bpr + (size_t)rx * 4;
                uint8_t *dst = self.prevBuf + (size_t)y * (size_t)rw * 3;
                for (int x = 0; x < rw; x++) {
                    dst[x * 3 + 0] = row[x * 4 + 0];
                    dst[x * 3 + 1] = row[x * 4 + 1];
                    dst[x * 3 + 2] = row[x * 4 + 2];
                }
            }
            if (self.useRoi) {
                fprintf(self.csv, "%.1f,0.0\n", frameUs);
            } else {
                fprintf(self.csv, "%.1f", frameUs);
                for (int t = 0; t < 144; t++) fputs(",0.0", self.csv);
                fputc('\n', self.csv);
            }
        } else if (self.useRoi) {
            uint64_t sum = 0;
            for (int y = 0; y < rh; y++) {
                const uint8_t *row = base + (size_t)(ry + y) * bpr + (size_t)rx * 4;
                uint8_t *prev = self.prevBuf + (size_t)y * (size_t)rw * 3;
                for (int x = 0; x < rw; x++) {
                    uint8_t b = row[x * 4 + 0], g = row[x * 4 + 1], r = row[x * 4 + 2];
                    sum += (uint64_t)abs((int)b - (int)prev[x * 3 + 0]) +
                           (uint64_t)abs((int)g - (int)prev[x * 3 + 1]) +
                           (uint64_t)abs((int)r - (int)prev[x * 3 + 2]);
                    prev[x * 3 + 0] = b;
                    prev[x * 3 + 1] = g;
                    prev[x * 3 + 2] = r;
                }
            }
            double meanDiff = (double)sum / (double)(need);
            fprintf(self.csv, "%.1f,%.4f\n", frameUs, meanDiff);
        } else {
            double tileSum[144];
            uint64_t tileCnt[144];
            memset(tileSum, 0, sizeof(tileSum));
            memset(tileCnt, 0, sizeof(tileCnt));
            for (int y = 0; y < rh; y += 2) {
                int gy = (y * 9) / rh;
                if (gy >= 9) gy = 8;
                const uint8_t *row = base + (size_t)(ry + y) * bpr + (size_t)rx * 4;
                uint8_t *prev = self.prevBuf + (size_t)y * (size_t)rw * 3;
                for (int x = 0; x < rw; x += 2) {
                    int gx = (x * 16) / rw;
                    if (gx >= 16) gx = 15;
                    int tid = gy * 16 + gx;
                    uint8_t b = row[x * 4 + 0], g = row[x * 4 + 1], r = row[x * 4 + 2];
                    tileSum[tid] += (double)(abs((int)b - (int)prev[x * 3 + 0]) +
                                             abs((int)g - (int)prev[x * 3 + 1]) +
                                             abs((int)r - (int)prev[x * 3 + 2]));
                    tileCnt[tid] += 3;
                    prev[x * 3 + 0] = b;
                    prev[x * 3 + 1] = g;
                    prev[x * 3 + 2] = r;
                }
            }
            fprintf(self.csv, "%.1f", frameUs);
            for (int t = 0; t < 144; t++) {
                double m = tileCnt[t] ? (tileSum[t] / (double)tileCnt[t]) : 0.0;
                fprintf(self.csv, ",%.4f", m);
            }
            fputc('\n', self.csv);
        }
    }
    CVPixelBufferUnlockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
}

@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        int fps = 120;
        const char *outPath = NULL;
        const char *roiStr = NULL;
        const char *pngStr = NULL;
        for (int i = 1; i < argc; i++) {
            if (strcmp(argv[i], "--fps") == 0 && i + 1 < argc) fps = atoi(argv[++i]);
            else if (strcmp(argv[i], "--out") == 0 && i + 1 < argc) outPath = argv[++i];
            else if (strcmp(argv[i], "--roi") == 0 && i + 1 < argc) roiStr = argv[++i];
            else if (strcmp(argv[i], "--save-png") == 0 && i + 1 < argc) pngStr = argv[++i];
        }
        if (!outPath) {
            fprintf(stderr, "Usage: sc_capture --out <csv> [--fps 120] [--roi WxH+X+Y] [--save-png path]\n");
            return 2;
        }
        FILE *csv = fopen(outPath, "w");
        if (!csv) {
            perror("fopen");
            return 1;
        }

        ScDiffDelegate *del = [[ScDiffDelegate alloc] init];
        del.csv = csv;
        if (pngStr) del.savePngPath = [NSString stringWithUTF8String:pngStr];
        if (roiStr) {
            int rw = 0, rh = 0, rx = 0, ry = 0;
            if (sscanf(roiStr, "%dx%d+%d+%d", &rw, &rh, &rx, &ry) == 4 && rw > 0 && rh > 0) {
                del.useRoi = YES;
                del.roiW = rw; del.roiH = rh; del.roiX = rx; del.roiY = ry;
            }
        }

        signal(SIGINT, on_sig);
        signal(SIGTERM, on_sig);

        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        __block SCDisplay *targetDisplay = nil;
        __block NSError *shareErr = nil;
        [SCShareableContent getShareableContentWithCompletionHandler:^(SCShareableContent *content, NSError *err) {
            shareErr = err;
            if (content.displays.count > 0) targetDisplay = content.displays.firstObject;
            dispatch_semaphore_signal(sem);
        }];
        dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
        if (!targetDisplay) {
            fprintf(stderr, "ScreenCaptureKit failed (grant Screen Recording permission): %s\n",
                    shareErr ? shareErr.localizedDescription.UTF8String : "no display");
            fclose(csv);
            return 1;
        }

        SCContentFilter *filter = [[SCContentFilter alloc] initWithDisplay:targetDisplay excludingWindows:@[]];
        SCStreamConfiguration *cfg = [[SCStreamConfiguration alloc] init];
        cfg.width = (size_t)targetDisplay.width * 2;
        cfg.height = (size_t)targetDisplay.height * 2;
        CGDisplayModeRef mode = CGDisplayCopyDisplayMode(targetDisplay.displayID);
        if (mode) {
            cfg.width = CGDisplayModeGetPixelWidth(mode);
            cfg.height = CGDisplayModeGetPixelHeight(mode);
            CGDisplayModeRelease(mode);
        }
        cfg.pixelFormat = kCVPixelFormatType_32BGRA;
        cfg.minimumFrameInterval = CMTimeMake(1, fps > 0 ? fps : 120);
        cfg.showsCursor = NO;
        cfg.queueDepth = 4;

        SCStream *stream = [[SCStream alloc] initWithFilter:filter configuration:cfg delegate:del];
        dispatch_queue_t q = dispatch_queue_create("dopamine.sc_capture", DISPATCH_QUEUE_SERIAL);
        NSError *addErr = nil;
        if (![stream addStreamOutput:del type:SCStreamOutputTypeScreen sampleHandlerQueue:q error:&addErr]) {
            fprintf(stderr, "addStreamOutput failed: %s\n", addErr.localizedDescription.UTF8String);
            fclose(csv);
            return 1;
        }

        __block NSError *startErr = nil;
        dispatch_semaphore_t startSem = dispatch_semaphore_create(0);
        [stream startCaptureWithCompletionHandler:^(NSError *err) {
            startErr = err;
            dispatch_semaphore_signal(startSem);
        }];
        dispatch_semaphore_wait(startSem, DISPATCH_TIME_FOREVER);
        if (startErr) {
            fprintf(stderr, "startCapture failed: %s\n", startErr.localizedDescription.UTF8String);
            fclose(csv);
            return 1;
        }

        while (!g_stop) {
            struct timespec ts = {0, 20000000L};
            nanosleep(&ts, NULL);
        }

        dispatch_semaphore_t stopSem = dispatch_semaphore_create(0);
        [stream stopCaptureWithCompletionHandler:^(NSError *err) {
            (void)err;
            dispatch_semaphore_signal(stopSem);
        }];
        dispatch_semaphore_wait(stopSem, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC));
        fflush(csv);
        fclose(csv);
    }
    return 0;
}
