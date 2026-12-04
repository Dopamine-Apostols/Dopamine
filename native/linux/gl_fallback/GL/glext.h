/*
 * Fallback wrapper forwarding <GL/glext.h> to HashLink's bundled <gl/glext.h>
 * when system mesa-libGL-devel headers are not installed (passed via -idirafter).
 */
#include <gl/glext.h>
