import port.engine.agal.AgalHxsl;
import port.engine.agal.AgalProgram;

class AgalFlipYTest {
    static var VERTEX = "a001000000a1001800000000000f03000000e400000000010000e4010000000000000001000f04010000e4000000000000000000000000";
    static var FRAGMENT = "a001000000a1012800000000000f03010000e4040000000000000005000010";
    static function main() {
        var v = new AgalProgram(haxe.io.Bytes.ofHex(VERTEX));
        var f = new AgalProgram(haxe.io.Bytes.ofHex(FRAGMENT));
        var shared = AgalHxsl.build(v, f, ["float2", "float2"]);
        var hasFlip = false;
        for (vr in shared.data.vars) {
            if (vr.name == "flipY" && vr.kind == hxsl.Ast.VarKind.Param && vr.type == hxsl.Ast.Type.TFloat) {
                hasFlip = true;
            }
        }
        if (!hasFlip) throw "flipY float Param missing";

        var cache = @:privateAccess new hxsl.Cache();
        var linkShader = cache.getLinkShader([hxsl.Output.Value("output.color")]);
        var linked = new hxsl.Linker(Default).link([@:privateAccess linkShader.shader.data, shared.data]);
        var split = new hxsl.Splitter().split(linked, false);
        var g = new hxsl.GlslOut();
        g.version = 330;
        var glsl = g.run(split[0]);
        var hlsl = new hxsl.HlslOut().run(split[0]);
        if (glsl.indexOf("flipY") < 0) throw "GLSL missing flipY: " + glsl;
        if (hlsl.indexOf("flipY") < 0) throw "HLSL missing flipY: " + hlsl;

        var vflat = new hxsl.Flatten().flatten(split[0], Vertex);
        var fflat = new hxsl.Flatten().flatten(split[1], Fragment);
        var varyings = new Map<String, Int>();
        var mslV = new hxsl.MslOut(varyings).run(vflat);
        var mslF = new hxsl.MslOut(varyings).run(fflat);
        if (mslV.indexOf("vertex s_out vertex_main(") < 0) throw "MSL vertex missing entry: " + mslV;
        if (mslV.indexOf("[[attribute(0)]]") < 0) throw "MSL vertex missing attribute(0): " + mslV;
        if (mslV.indexOf("[[buffer(9)]]") < 0) throw "MSL vertex missing buffer(9): " + mslV;
        if (mslV.indexOf("struct _Locals {") < 0 || mslV.indexOf("float4 _position;") < 0) throw "MSL vertex missing _Locals _position: " + mslV;
        if (mslF.indexOf("fragment s_out fragment_main(") < 0) throw "MSL fragment missing entry: " + mslF;
        if (mslF.indexOf("[[texture(0)]]") < 0 || mslF.indexOf(".sample(") < 0) throw "MSL fragment missing texture sample: " + mslF;
        if (mslF.indexOf("struct _Locals {") < 0 || (mslF.indexOf("float4 color2;") < 0 && mslF.indexOf("float4 _color;") < 0)) throw "MSL fragment missing _Locals: " + mslF;

        // Regression test: hoisted TBlock-in-value helper (_val0) must share locals via thread _Locals &_l
        var locA : hxsl.Ast.TVar = { id: 9001, name: "acc", type: TFloat, kind: Local };
        var locB : hxsl.Ast.TVar = { id: 9002, name: "tmp", type: TFloat, kind: Local };
        var outC : hxsl.Ast.TVar = { id: 9003, name: "OUTPUT0", type: TVec(4, VFloat), kind: Output };
        var p : hxsl.Ast.Position = null;
        var valBlock : hxsl.Ast.TExpr = {
            e: TBlock([
                { e: TVarDecl(locB, { e: TBinop(OpAdd, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }), t: TFloat, p: p }), t: TVoid, p: p },
                { e: TVar(locB), t: TFloat, p: p }
            ]),
            t: TFloat,
            p: p
        };
        var helperShader : hxsl.Ast.ShaderData = {
            name: "HelperTest",
            vars: [outC, locA],
            funs: [{
                kind: Fragment,
                ref: { id: 9004, name: "fragment", type: TFun([]), kind: Function },
                args: [],
                ret: TVoid,
                expr: {
                    e: TBlock([
                        { e: TBinop(OpAssign, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(2.0)), t: TFloat, p: p }), t: TFloat, p: p },
                        { e: TBinop(OpAssign, { e: TVar(outC), t: TVec(4, VFloat), p: p }, { e: TCall({ e: TGlobal(Vec4), t: TFun([]), p: p }, [valBlock, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }]), t: TVec(4, VFloat), p: p }), t: TVec(4, VFloat), p: p }
                    ]),
                    t: TVoid,
                    p: p
                }
            }]
        };
        var mslH = new hxsl.MslOut().run(helperShader);
        if (mslH.indexOf("struct _Locals {") < 0) throw "MSL helper shader missing struct _Locals: " + mslH;
        if (mslH.indexOf("thread _Locals &_l") < 0) throw "MSL helper missing thread _Locals &_l param: " + mslH;
        if (mslH.indexOf("_l.tmp = _l.acc + 1.0f;") < 0) throw "MSL helper not referencing _l locals: " + mslH;
        if (mslH.indexOf("_val0(_in, _out, _l)") < 0) throw "MSL helper call missing _l arg: " + mslH;
    }
}
