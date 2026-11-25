package port.runtime.services;

import haxe.io.Bytes;

class UdpEndpoint {
    public var bound(default, null):Bool = false;
    public var connected(default, null):Bool = false;
    public var receiving(default, null):Bool = false;
    public var localAddress(default, null):String = null;
    public var localPort(default, null):Int = 0;
    public var remoteAddress(default, null):String = null;
    public var remotePort(default, null):Int = 0;

    var closed:Bool = false;
    #if (hl || cpp || neko)
    var socket:Null<sys.net.UdpSocket> = null;
    var remote:Null<sys.net.Address> = null;
    var chunk:Bytes = Bytes.alloc(65536);
    #end
    #if hl
    var fastHandle:Int = -1;
    var remoteIpHost:Int = 0;
    #end

    public function new() {}

    public static var supported(get, never):Bool;

    static function get_supported():Bool {
        #if (hl || cpp || neko)
        return true;
        #else
        return false;
        #end
    }

    static function hostOrderIp(addr:String):Int {
        var ip = new sys.net.Host(addr).ip;
        // sys.net.Host.ip is network byte order on HL; convert to host uint32 for native send
        return ((ip & 0xFF) << 24) | ((ip & 0xFF00) << 8) | ((ip >>> 8) & 0xFF00) | ((ip >>> 24) & 0xFF);
    }

    static function ipToString(ip:Int):String {
        return ((ip >>> 24) & 0xFF) + "." + ((ip >>> 16) & 0xFF) + "." + ((ip >>> 8) & 0xFF) + "." + (ip & 0xFF);
    }

    public function bind(port:Int = 0, address:String = "0.0.0.0"):Void {
        if (closed || bound) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        if (port < 0 || port > 65535) throw new ServiceError(2003, "Invalid socket port number specified.");
        #if hl
        if (Sys.getEnv("DOPAMINE_FAST_NET") != "0") {
            var boundPort = 0;
            var ipStr = (address == null || address == "" || address == "0.0.0.0") ? "" : address;
            var h = DopamineUdpNative.udp_open(@:privateAccess ipStr.toUtf8(), port, boundPort);
            if (h >= 0) {
                fastHandle = h;
                bound = true;
                localAddress = (ipStr == "") ? "0.0.0.0" : ipStr;
                localPort = boundPort;
                return;
            }
        }
        #end
        #if (hl || cpp || neko)
        var s = new sys.net.UdpSocket();
        try {
            s.bind(new sys.net.Host(address), port);
        } catch (e:Dynamic) {
            try s.close() catch (_:Dynamic) {}
            throw new ServiceError(2031, "Socket Error: cannot bind " + address + ":" + port);
        }
        socket = s;
        bound = true;
        var info = s.host();
        localAddress = info.host.toString();
        localPort = info.port;
        #else
        throw new ServiceError(2031, "Socket Error: UDP is not available on this target");
        #end
    }

    public function connect(address:String, port:Int):Void {
        if (closed) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        if (port <= 0 || port > 65535) throw new ServiceError(2003, "Invalid socket port number specified.");
        if (!bound) bind(0, "0.0.0.0");
        #if hl
        if (fastHandle >= 0) {
            remoteIpHost = hostOrderIp(address);
            remoteAddress = address;
            remotePort = port;
            connected = true;
            return;
        }
        #end
        #if (hl || cpp || neko)
        remote = new sys.net.Address();
        remote.host = new sys.net.Host(address).ip;
        remote.port = port;
        remoteAddress = address;
        remotePort = port;
        connected = true;
        #end
    }

    public function receive():Void {
        if (closed || !bound) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        receiving = true;
    }

    public function send(bytes:Bytes, offset:Int = 0, length:Int = 0, address:String = null, port:Int = 0):Void {
        if (closed) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        if (length == 0) length = bytes.length - offset;
        if (offset < 0 || length < 0 || offset + length > bytes.length)
            throw new ServiceError(2006, "The supplied index is out of bounds.");
        if (connected && address != null) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        if (!connected && address == null) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        if (!bound) bind(0, "0.0.0.0");
        #if hl
        if (fastHandle >= 0) {
            var ip = connected ? remoteIpHost : hostOrderIp(address);
            var p = connected ? remotePort : port;
            var sent = DopamineUdpNative.udp_send(fastHandle, ip, p, bytes.getData().bytes, offset, length);
            if (sent < 0) throw new ServiceError(2031, "Socket Error: send failed");
            return;
        }
        #end
        #if (hl || cpp || neko)
        var to = remote;
        if (!connected) {
            to = new sys.net.Address();
            to.host = new sys.net.Host(address).ip;
            to.port = port;
        }
        try {
            socket.sendTo(bytes, offset, length, to);
        } catch (e:Dynamic) {
            throw new ServiceError(2031, "Socket Error: send failed");
        }
        #end
    }

    public function poll():Array<Datagram> {
        var out:Array<Datagram> = [];
        #if hl
        if (fastHandle >= 0) {
            if (!receiving || closed) return out;
            var srcIp = 0;
            var srcPort = 0;
            while (true) {
                var n = DopamineUdpNative.udp_pop(fastHandle, chunk.getData().bytes, chunk.length, srcIp, srcPort);
                if (n <= 0) break;
                if (connected && (srcIp != remoteIpHost || srcPort != remotePort)) continue;
                out.push({data: chunk.sub(0, n), address: ipToString(srcIp), port: srcPort});
            }
            return out;
        }
        #end
        #if (hl || cpp || neko)
        if (!receiving || closed || socket == null) return out;
        var from = new sys.net.Address();
        while (true) {
            var ready = try sys.net.Socket.select([socket], null, null, 0).read.length > 0 catch (_:Dynamic) false;
            if (!ready) break;
            var n = try socket.readFrom(chunk, 0, chunk.length, from) catch (_:Dynamic) -1;
            if (n < 0) break;
            if (connected && (from.host != remote.host || from.port != remote.port)) continue;
            var host = from.getHost();
            out.push({data: chunk.sub(0, n), address: host.toString(), port: from.port});
        }
        #end
        return out;
    }

    public function close():Void {
        if (closed) throw new ServiceError(2002, "Operation attempted on invalid socket.");
        closed = true;
        bound = connected = receiving = false;
        #if hl
        if (fastHandle >= 0) {
            DopamineUdpNative.udp_close(fastHandle);
            fastHandle = -1;
        }
        #end
        #if (hl || cpp || neko)
        if (socket != null) {
            try socket.close() catch (_:Dynamic) {}
            socket = null;
        }
        #end
    }
}

#if hl
@:hlNative("dopamine")
private extern class DopamineUdpNative {
    @:hlNative("dopamine", "net_udp_open") static function udp_open(bindIp:hl.Bytes, bindPort:Int, outPort:hl.Ref<Int>):Int;
    @:hlNative("dopamine", "net_udp_send") static function udp_send(handle:Int, ipHost:Int, port:Int, data:hl.Bytes, offset:Int, len:Int):Int;
    @:hlNative("dopamine", "net_udp_pop") static function udp_pop(handle:Int, outBuf:hl.Bytes, maxLen:Int, outIp:hl.Ref<Int>, outPort:hl.Ref<Int>):Int;
    @:hlNative("dopamine", "net_udp_close") static function udp_close(handle:Int):Void;
}
#end

typedef Datagram = {data:Bytes, address:String, port:Int};
