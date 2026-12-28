"""Independent VMD fixtures. No dance data, models, or sound recordings are required."""
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
import bisect
import hashlib
import io
import math
import random
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mmd_probe
import vmd_edit as edit
import vmd_toolkit as toolkit
sys.path.pop(0)


def block(*rows):
    return struct.pack("<I", len(rows)) + b"".join(rows)


def fixture(*, morphs=(("まばたき", 4, .5), ("あ", 6, .125)),
            extra=False, legacy=False, time=lambda t: t, bones=(("センター", 2),)):
    """Build known bytes directly, independently of both readers and the VMD writer."""
    header = b"Vocaloid Motion Data file" if legacy else b"Vocaloid Motion Data 0002"
    out = header.ljust(30, b"\0") + b"actor".ljust(10 if legacy else 20, b"\0")
    out += block(*(struct.pack("<15sI7f64s", n.encode("cp932"), time(t),
                              1, 2, 3, 0, 0, 0, 1, bytes(range(64))) for n, t in bones))
    out += block(*(struct.pack("<15sIf", n.encode("cp932"), time(t), w) for n, t, w in morphs))
    if extra:
        out += block(struct.pack("<I7f24sIB", time(8), -20, 0, 1, 2, .1, .2, .3, bytes(range(24)), 30, 0))
        out += block(struct.pack("<I6f", time(10), 1, .5, .5, 0, 1, 0))
    else:
        out += block() + block()
    out += block(struct.pack("<IBf", time(12), 1, .125))
    out += block(struct.pack("<IBI20sB20sB", time(14), 1, 2, b"leftIK", 1, b"rightIK", 0),
                 struct.pack("<IBI", time(16), 0, 0))
    return out


def call(fn, args):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = fn(list(map(str, args)))
    return code, out.getvalue()


class FileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.src = self.root / "入力.vmd"
        self.out = self.root / "result.vmd"


class VmdEditTests(FileTest):
    def test_retime_all_sections_and_ik_lists_only_changes_timestamps(self):
        for legacy in (False, True):
            raw = fixture(extra=True, legacy=legacy)
            data, report = edit.retime(raw, Fraction(3, 2), -1)
            self.assertEqual(data, fixture(extra=True, legacy=legacy, time=lambda t: (3 * t) // 2 - 1))
            self.assertEqual(report["last_key"], 23)
            self.assertEqual(report["keys"], dict(bones=1, morphs=2, camera=1, lights=1, shadow=1, display_ik=2))
            self.assertEqual(edit.retime(raw, Fraction(1), 0)[0], raw)

    def test_round_once_then_add_offset(self):
        data, _ = edit.retime(fixture(bones=(("a", 1), ("b", 3))), Fraction(1, 2), 1)
        self.assertEqual(data, fixture(bones=(("a", 1), ("b", 3)), time=lambda t: round(t / 2) + 1))

    def test_retime_rejects_time_overflow_collisions_and_bad_data(self):
        raw = fixture()
        for src, scale, offset in ((raw, 1, -3), (raw, 1, 2**32 - 16), (raw, 0, 1),
                                   (raw, -1, 1), (raw, Fraction(1, 100), 1),
                                   (raw + b"opaque", 1, 0), (raw[:-1], 1, 0),
                                   (fixture(morphs=(("a", 5, float("nan")),)), 1, 0),
                                   (fixture(bones=(("b", 1), ("b", 1))), 1, 0)):
            with self.subTest(scale=scale, offset=offset, size=len(src)), self.assertRaises(ValueError):
                edit.retime(src, Fraction(scale), offset)

    def test_cli_dry_run_no_overwrite_and_no_partial_on_failure(self):
        self.src.write_bytes(fixture())
        cmd = ["retime", self.src, self.out]
        code, text = call(edit.main, [*cmd, "--dry-run", "--scale", "3/2", "--offset-frames", 7])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["last_key"], 31)
        self.assertFalse(self.out.exists())
        for arg in ("0", "1/0", "nan", "0.001"):
            self.assertEqual(call(edit.main, [*cmd, "--scale", arg])[0], 1)
            self.assertFalse(self.out.exists())
        self.assertEqual(call(edit.main, [*cmd, "--offset-frames", 3])[0], 0)
        self.assertEqual(call(edit.main, cmd)[0], 1)
        self.assertEqual(self.out.read_bytes(), fixture(time=lambda t: t+3))
        self.assertEqual(self.src.read_bytes(), fixture())

    def test_replace_entire_mouth_tracks_keeps_base_blink_bones_and_tail(self):
        source = [(n, 1, .75) for n in "あいうえお"]
        donor = fixture(morphs=source + [("まばたき", 1, 1)], bones=(("other", 36),))
        for legacy in (True, False):
            body = fixture(legacy=legacy, morphs=[("あ", 0, .25), ("まばたき", 4, .5), ("あ", 8, .5)])
            result, report = edit.merge_face(body, donor, mouth_only=True, conflict="replace", offset=3)
            self.assertEqual(result, fixture(legacy=legacy, morphs=[("まばたき", 4, .5)] +
                                             [(n, 4, .75) for n in "あいうえお"]))
            self.assertEqual(report["removed_keys"], 2)
            self.assertEqual(report["replaced"], ["あ"])
            self.assertEqual(report["skipped"], ["まばたき"])
            self.assertEqual(report["ignored_source_keys"]["bones"], 1)

    def test_conflict_policy_keep_and_default_refusal(self):
        donor = fixture(morphs=[("あ", 99, .75), ("う", 3, .5)])
        with self.assertRaises(ValueError):
            edit.merge_face(fixture(), donor)
        result, info = edit.merge_face(fixture(), donor, conflict="keep")
        self.assertEqual(result, fixture(morphs=[("まばたき", 4, .5), ("あ", 6, .125), ("う", 3, .5)]))
        self.assertEqual(info["imported"], ["う"])
        with self.assertRaises(ValueError):
            edit.merge_face(fixture(), fixture(), conflict="keep")

    def test_custom_morph_and_target_model_name_check(self):
        donor = fixture(morphs=[("Open", 1, .75), ("Blink", 3, 1)])
        for model in ({"morphs": []}, {"morphs": ["Open"], "morphs_duplicates": ["Open"]}):
            with self.assertRaises(ValueError):
                edit.merge_face(fixture(), donor, morphs=["Open"], target_model=model)
        _, info = edit.merge_face(fixture(), donor, morphs=["Open"], target_model={"morphs": ["Open"]})
        self.assertEqual(info["imported"], ["Open"])
        self.assertTrue(info["model_checked"])

    def test_merge_refuses_missing_or_invalid_tracks_and_camera(self):
        raw = fixture()
        for body, donor, kw in ((raw, fixture(extra=True), {}), (fixture(extra=True), raw, {}),
                                (raw, raw, dict(morphs=["absent"])),
                                (raw, fixture(morphs=[("Other", 1, 1)]), dict(mouth_only=True)),
                                (raw, fixture(morphs=[("う", 0, 1)]), dict(offset=-1)),
                                (raw, raw[:-1], {}), (raw, raw + b"opaque", {})):
            with self.assertRaises(ValueError):
                edit.merge_face(body, donor, **kw)

    def test_merge_cli_imports_named_tracks_and_reports_dry_run(self):
        self.src.write_bytes(fixture())
        face = self.root / "face.vmd"
        face.write_bytes(fixture(morphs=[("A", 0, .5), ("B", 8, 1), ("C", 9, 1)]))
        cmd = ["merge-face", self.src, face]
        args = ["--morph", "A", "--morph", "B"]
        code, out = call(edit.main, [*cmd, *args, "--dry-run"])
        self.assertEqual((code, json.loads(out)["imported"]), (0, ["A", "B"]))
        self.assertEqual(call(edit.main, [*cmd, self.out, *args])[0], 0)
        self.assertEqual(mmd_probe.motion(self.out)["sections"]["morphs"]["keys"], 4)

    def test_model_option_reads_pmx_and_pmd_names_before_writing(self):
        # Minimal model tables for the parsers. Empty meshes are not DCC fixtures.
        def models(names):
            pmx = b"PMX " + struct.pack("<fB8B", 2.0, 8, 1, 0, 1, 1, 1, 1, 1, 1)
            pmx += bytes(36) + struct.pack("<i", len(names))
            pmd = b"Pmd" + struct.pack("<f", 1.0) + bytes(292) + struct.pack("<H", len(names))
            for name in names:
                raw = name.encode("utf-8")
                pmx += struct.pack("<i", len(raw)) + raw + struct.pack("<iBBi", 0, 3, 1, 0)
                pmd += struct.pack("<20sIB", name.encode("cp932"), 0, 3)
            return {".pmx": pmx + bytes(12), ".pmd": pmd}

        self.src.write_bytes(fixture())
        face = self.root / "face.vmd"
        face.write_bytes(fixture(morphs=[("え", 4, .5)]))
        for names, expected in ((["え"], 0), (["う"], 1), (["え", "え"], 1)):
            for ext, data in models(names).items():
                model = self.root / ("actor"+ext)
                model.write_bytes(data)
                with self.subTest(ext=ext, names=names):
                    code, text = call(edit.main, ["merge-face", self.src, face, "--model", model, "--dry-run"])
                    self.assertEqual(code, expected)
                    if not code:
                        self.assertTrue(json.loads(text)["model_checked"])


class ReductionTests(FileTest):
    """Check exact byte retention, sparse intervals, sign changes and local error limits."""

    def test_true_bypass_is_byte_exact_both_headers_and_all_other_sections(self):
        for legacy in (False, True):
            raw = fixture(legacy=legacy, bones=[("a", 7), ("b", 3), ("a", 0), ("a", 1)], extra=True)
            actual, info = toolkit.smooth_bytes(raw, alpha=1., decimate=0.)
            self.assertEqual(actual, raw)
            self.assertEqual((info["before"], info["after"]), (4, 4))

    def test_selected_only_preserves_other_records_padding_header_and_tail(self):
        bones = [("a", 7), ("b", 3), ("a", 0), ("b", 1), ("a", 1)]
        for legacy in (True, False):
            prefix = 40 if legacy else 50
            b = prefix+4
            raw = bytearray(fixture(bones=bones, extra=True, legacy=legacy))
            # Preserve non-canonical padding on b. Never transcode other tracks.
            raw[b+111+4:b+111+6] = b"XX"
            for i in (0, 2, 4):
                raw[b+111*i+47:b+111*(i+1)] = toolkit.pack_bone_interp()
            reduced, report = toolkit.smooth_bytes(bytes(raw), alpha=1., only_bones=["a"])
            expect = raw[:prefix]+struct.pack("<I", 4)+raw[b:b+4*111]+raw[b+5*111:]
            self.assertEqual(reduced, expect)
            self.assertEqual(list(report["tracks"]), ["a"])

    def test_dry_run_digest_and_output_protection(self):
        keys = [toolkit.BoneFrame("a", i, pos=(i % 2, 0, 0)) for i in range(20)]
        toolkit.VmdData("test", keys).save(self.src)
        raw = self.src.read_bytes()
        args = ["--only-bone", "a", "--rotation-deg", ".01"]
        code, first = call(toolkit.main, ["smooth", self.src, "--dry-run", *args])
        self.assertEqual(code, 0)
        self.assertEqual([self.src], list(self.root.iterdir()))
        code, second = call(toolkit.main, ["smooth", self.src, self.out, *args])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(first)["sha256"], hashlib.sha256(self.out.read_bytes()).hexdigest())
        self.assertEqual(json.loads(first)["sha256"], json.loads(second)["sha256"])
        self.assertGreater(json.loads(second)["tracks"]["a"]["edited_retained"], 0)
        code, _ = call(toolkit.main, ["smooth", self.src, self.src, *args])
        self.assertNotEqual(code, 0)
        self.assertEqual(self.src.read_bytes(), raw)

    def test_reject_missing_duplicate_bad_parameters_and_empty_motion(self):
        raw = fixture()
        for kw in [{"only_bones":["?"]}, {"only_bones":["センター"]*2}, {"alpha":0}, {"alpha":1.1},
                   {"decimate":-1}, {"rotation_deg":0}, {"rotation_deg":181},
                   {"alpha":float("nan")}, {"decimate":float("inf")}, {"rotation_deg":float("nan")}]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                toolkit.smooth_bytes(raw, **kw)
        for bad in [fixture(bones=[]), fixture(bones=[("a", 1), ("a", 1)]), fixture(bones=[(" ", 1)]), raw[:-3]]:
            with self.assertRaises(ValueError):
                toolkit.smooth_bytes(bad)
        self.src.write_bytes(raw)
        self.assertEqual(call(toolkit.main, ["smooth", self.src])[0], 1)

    def test_recheck_all_previous_keys_for_angular_drift(self):
        # Small increments near a large interval do not bound reconstruction error.
        keys = [toolkit.BoneFrame("jaw", t, rot=(0, 0, math.sin(a/2), math.cos(a/2)))
                for t in range(91) for a in [math.radians(3.*math.sin(t*math.pi/90))]]
        out = toolkit._reduce_track(keys, .002, .02)
        self.assertGreater(len(out), 2)
        self.assertLess(len(out), len(keys))
        self.assertIn(45, [k.frame for k in out])
        self.check_all_times(keys, out, .002, .02)

    def test_nonuniform_times_antipodal_rotation_and_long_tracks(self):
        rng = random.Random(279)
        for trial in range(8):
            keys = []
            f = 0
            for i in range(247):
                f += rng.randrange(1, 9)
                a = .15*math.sin(f*.011) + f*.003
                sign = rng.choice([-1,1])
                q = (0., sign*math.sin(.5*a), 0., sign*math.cos(.5*a))
                p = (math.sin(f*.02)*.1, math.cos(f*.003)*.4, .01*trial)
                keys.append(toolkit.BoneFrame("foot", f, pos=p, rot=q))
            out = toolkit._reduce_track(keys, .001, .025)
            self.assertLess(len(out), len(keys))
            self.check_all_times(keys, out, .001, .025)

    def check_all_times(self, source, out, pos_tol, ang_tol):
        # Independent fixed-axis calculation using angle unwrapping and atan2.
        self.assertIs(source[0], out[0])
        self.assertIs(source[-1], out[-1])
        times = [k.frame for k in out]
        for k in source:
            i = bisect.bisect_left(times, k.frame)
            if times[i] == k.frame:
                continue
            a,b = out[i-1],out[i]
            t = (k.frame-a.frame)/(b.frame-a.frame)
            self.assertLessEqual(math.dist(k.pos, [(1-t)*u+t*v for u,v in zip(a.pos,b.pos)]), pos_tol+1e-10)
            angle = lambda q: 2*math.atan2(q[1]+q[2], q[3])
            turn = lambda x: math.remainder(x, 2*math.pi)
            delta = turn(angle(b.rot)-angle(a.rot))
            for theta in (delta*t, 2*math.atan2(t*math.sin(delta/2), 1-t+t*math.cos(delta/2))):
                err = turn(angle(k.rot)-angle(a.rot)-theta)
                self.assertLessEqual(abs(math.degrees(err)), ang_tol+1e-8)

    def test_half_turn_keeps_intermediate_direction(self):
        keys = [toolkit.BoneFrame("head", f, rot=(0,math.sin(-f*math.pi/4),0,math.cos(f*math.pi/4)))
                for f in (0, 1, 2)]
        self.assertEqual(toolkit._reduce_track(keys, 1., 180.), keys)

    def test_position_norm_instead_of_each_coordinate(self):
        keys = [toolkit.BoneFrame("hand", i, pos=(v,v,v)) for i,v in enumerate([0,.0015,0])]
        self.assertEqual(toolkit._reduce_track(keys, .002, .01), keys)

    def test_keep_custom_interval_and_neighbours(self):
        keys = [toolkit.BoneFrame("arm", i) for i in range(10)]
        keys[5].interp=toolkit.pack_bone_interp(x=(20, 0, 70, 127))
        out=toolkit._reduce_track(keys, 1., 1.)
        self.assertTrue({0,4,5,6,9}.issubset({k.frame for k in out}))

    def test_mixed_axis_rotation_after_binary_roundtrip(self):
        # Independent rotation interpolation via a relative quaternion and atan2.
        # Compare both interpolation rules after float32 encoding, EMA and sign flips.
        def unit(q):
            return tuple(v/math.hypot(*q) for v in q)

        def inv(q):
            return (-q[0],-q[1],-q[2],q[3])

        def mul(a,b):
            x,y,z,w = a
            p,q,r,s = b
            return (w*p+x*s+y*r-z*q, w*q+y*s+z*p-x*r,
                    w*r+z*s+x*q-y*p, w*s-x*p-y*q-z*r)

        def power(q,t):
            v = math.hypot(*q[:3])
            if v < 1.e-15:
                return (0.,0.,0.,1.)
            a = math.atan2(v,q[3])*t
            return (*[x*math.sin(a)/v for x in q[:3]],math.cos(a))

        def read(buf):
            table = {}
            for i in range(struct.unpack_from("<I",buf,50)[0]):
                t,*v,curve = struct.unpack_from("<I7f64s",buf,54+i*111+15)
                table[t] = (tuple(v[:3]),unit(v[3:]),curve)
            return table

        rng = random.Random(20261227)
        f = 0
        keys = []
        for j in range(281):
            f += rng.randint(1,4)
            ax = unit((math.cos(.006*f),.3,math.sin(.012*f)))
            theta = .005*f+.13*math.sin(.01*f)
            h = rng.choice((-1,1))
            rot = (*[h*x*math.sin(theta) for x in ax],h*math.cos(theta))
            p = (.22*math.sin(f*.015),.12*math.cos(f*.009),f*.001)
            k = toolkit.BoneFrame("首",f,pos=p,rot=rot)
            if j in (0,4,89,90,145,227,280):
                k.interp = toolkit.pack_bone_interp(r=(24,3,55,120))
            keys.append(k)
        toolkit.VmdData("control",keys).save(self.src)
        raw = self.src.read_bytes()
        for alpha in (1.,.35,.05):
            base = read(toolkit.smooth_bytes(raw,alpha=alpha,decimate=0)[0])
            data,report = toolkit.smooth_bytes(raw,alpha=alpha,decimate=.002,rotation_deg=.085)
            out = read(data)
            self.assertEqual(len(out),report["after"])
            self.assertLess(len(out),len(base)-20)
            times = sorted(out)
            self.assertTrue(all(out[t]==base[t] for t in times))
            for j,k in enumerate(keys):
                if k.interp != toolkit.pack_bone_interp():
                    for n in keys[max(0,j-1):j+2]:
                        self.assertIn(n.frame,out)
                if k.frame in out:
                    continue
                i = bisect.bisect(times,k.frame)
                lo,hi = times[i-1],times[i]
                t = (k.frame-lo)/(hi-lo)
                pos,q,curve = base[k.frame]
                a,u,_ = out[lo]
                b,v,_ = out[hi]
                self.assertLessEqual(math.dist(pos,[(1-t)*x+t*y for x,y in zip(a,b)]),.0020000001)
                if mul(inv(u),v)[3]<0:
                    v = tuple(-x for x in v)
                linear = unit([(1-t)*x+t*y for x,y in zip(u,v)])
                spherical = mul(u,power(mul(inv(u),v),t))
                for estimate in (linear,spherical):
                    delta = mul(inv(q),estimate)
                    error = math.degrees(2*math.atan2(math.hypot(*delta[:3]),abs(delta[3])))
                    self.assertLessEqual(error,.08500001)

    def test_cli_parameter_limits_and_existing_output(self):
        raw = fixture(bones=[("首",t) for t in range(4)])
        self.src.write_bytes(raw)
        for args in (["--alpha","0.049999"],["--alpha","1.01"],["--decimate","-1"],
                     ["--rotation-deg","0"],["--only-bone","首","--only-bone","首"]):
            self.assertEqual(call(toolkit.main,["smooth",self.src,self.out,*args])[0],1)
            self.assertFalse(self.out.exists())
        args = ["smooth",self.src,self.out,"--alpha",".05","--rotation-deg","180"]
        self.out.write_bytes(b"prior result")
        code,text = call(toolkit.main,args+["--dry-run"])
        self.assertEqual(code,0)
        result = json.loads(text)
        self.assertTrue(result["dry_run"])
        self.assertEqual((result["before"],result["after"]),(4,4))
        self.assertEqual(call(toolkit.main,args)[0],1)
        self.assertEqual(self.out.read_bytes(),b"prior result")
        self.assertEqual(self.src.read_bytes(),raw)

    def test_reduction_uses_actual_nonuniform_frame_indices(self):
        pairs = [(0,0.),(1,.01),(99,.99),(100,1.)]
        keys = [toolkit.BoneFrame("leg",i,pos=(x,0,0)) for i,x in pairs]
        self.assertEqual([k.frame for k in toolkit._reduce_track(keys,.001,.02)],[0,100])
        keys[2].pos = (.66,0,0)
        self.assertIn(99,[k.frame for k in toolkit._reduce_track(keys,.001,.02)])

    def test_nlerp_disagreement_is_checked_even_on_a_spherical_arc(self):
        # One of the two reconstruction conventions differs away from the midpoint.
        keys = [toolkit.BoneFrame("arm", i, rot=(0.,math.sin(i*math.pi/6),0.,math.cos(i*math.pi/6)))
                for i in (0,1,2)]
        keys[1].frame=1
        keys[1].rot=(0.,math.sin(math.pi/12),0.,math.cos(math.pi/12))
        keys[2].frame=4
        self.assertEqual(toolkit._reduce_track(keys, .002, .02), keys)


class ToolkitRegressionTests(FileTest):
    def test_decimation_preserves_pre_turn_hold_and_custom_curves(self):
        custom = toolkit.pack_bone_interp(r=(10, 85, 45, 127))
        keys = [toolkit.BoneFrame("turn", 0), toolkit.BoneFrame("turn", 30),
                toolkit.BoneFrame("turn", 31, rot=(0, 1, 0, 0))]
        keys += [toolkit.BoneFrame("curve", i, interp=custom) for i in range(3)]
        keys += [toolkit.BoneFrame("linear", i, pos=(i, 0, 0)) for i in range(3)]
        toolkit.VmdData("actor", keys).save(self.src)
        self.assertEqual(call(toolkit.main, ["smooth", self.src, self.out, "--alpha", "1"])[0], 0)
        result = toolkit.VmdData.load(self.out)
        for name, expected in (("turn", [0, 30, 31]), ("curve", [0, 1, 2]), ("linear", [0, 2])):
            self.assertEqual([k.frame for k in result.bones if k.name == name], expected)

    def test_full_width_names_never_collapse_in_transform(self):
        names = ["12345678901234L", "12345678901234R", "1234567890123右"]
        data = toolkit.VmdData("12345678901234567890", [toolkit.BoneFrame(n, 1) for n in names])
        data.save(self.src)
        self.assertEqual(call(toolkit.main, ["transform", self.src, self.out])[0], 0)
        self.assertEqual(self.src.read_bytes(), self.out.read_bytes())
        for value in ("12345678901234右", "😃", "abc\0def"):
            with self.assertRaises(ValueError):
                toolkit.fixed_name(value, 15)

    def test_invalid_or_collapsing_transform_creates_no_file(self):
        toolkit.VmdData("actor", [toolkit.BoneFrame("a", t) for t in (0, 1)]).save(self.src)
        for scale in ("0", "-1", ".5", "nan", "inf"):
            self.assertEqual(call(toolkit.main, ["transform", self.src, self.out, "--fps-scale", scale])[0], 1)
            self.assertFalse(self.out.exists())

    def test_absolute_beat_grid_with_intro_and_no_drift(self):
        for style, beats, offset in (("dynamic", 4, 0), ("cinematic", 8, .35), ("idol", 4, .5)):
            out = self.root / (style + ".vmd")
            code, _ = call(toolkit.main, ["generate-camera", out, "--duration", 180, "--bpm", 128,
                                          "--style", style, "--beat-offset", offset])
            self.assertEqual(code, 0)
            cams = toolkit.VmdData.load(out).cameras
            self.assertEqual((cams[0].frame, cams[-1].frame), (0, 5399))
            for i in range(2, len(cams), 2):
                self.assertEqual(cams[i].frame, cams[i-1].frame + 1)
                exact = offset * 30 + (i // 2) * beats * 1800 / 128
                self.assertLessEqual(abs(cams[i].frame - exact), .5)
            if style == "dynamic":
                self.assertEqual(cams[190].frame, 5344)

    def test_invalid_first_beat_not_written(self):
        for offset in ("-1", "30", "nan"):
            self.assertEqual(call(toolkit.main, ["generate-camera", self.out, "--beat-offset", offset])[0], 1)
            self.assertFalse(self.out.exists())

    def wav(self, pcm, width=2, channels=2):
        path = self.root / "sample.wav"
        with wave.open(str(path), "wb") as output:
            output.setparams((channels, width, 16000, 0, "NONE", "uncompressed"))
            output.writeframes(pcm)
        return path

    def test_right_only_and_antiphase_survive_stereo_analysis(self):
        for left in (0, -18000):
            path = self.wav(struct.pack("<hh", left, 18000)*16000)
            auto = toolkit.wav_envelope(path)
            self.assertEqual(auto, toolkit.wav_envelope(path, 2))
            self.assertEqual(len(auto[0]), 30)
            self.assertGreater(min(auto[0]), .5)
            if left == 0:
                self.assertEqual(max(toolkit.wav_envelope(path, 1)[0]), 0)
                self.assertEqual(call(toolkit.main, ["lipsync", path, self.out, "--no-blink"])[0], 0)
                self.assertGreater(max(m.weight for m in toolkit.VmdData.load(self.out).morphs), .3)

    def test_tail_samples_and_partial_window_in_8_bit_pcm(self):
        path = self.wav(bytes([128])*15999 + bytes([255, 0]), 1, 1)
        energy, _ = toolkit.wav_envelope(path)
        self.assertEqual(len(energy), 31)
        self.assertEqual(max(energy[:29]), 0)
        self.assertGreater(energy[29], 0)
        self.assertEqual(energy[30], 1)

    def test_missing_channel_and_truncated_wav_fail_without_output(self):
        path = self.wav(bytes(4000))
        for channel in (0, 3):
            with self.assertRaises(ValueError):
                toolkit.wav_envelope(path, channel)
        path.write_bytes(path.read_bytes()[:-1])
        self.assertEqual(call(toolkit.main, ["lipsync", path, self.out])[0], 1)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
