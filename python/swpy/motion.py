"""Motion studies (Basic Motion or animation): motors, calculation, component poses over time.
Used through `Model.motion_study`.

    study = asm.motion_study("Spin")                 # a new study (or the existing one of that name)
    study.motor(face, 10.0)                          # rotary motor, 10 rad/s about the face's axis
    study.duration = 1.0
    study.calculate()
    for pose in study.poses([0, 0.5, 1.0], [rotor]):
        print(pose["time"], pose["transforms"]["rotor-1"])
    study.close()                                    # back to the Model tab (components return)

The native results object (IMotionStudyResults) gives zeros for Basic Motion, and Motion Analysis
needs the SOLIDWORKS Motion add-in: poses come from the component transforms at each time.
"""
import math

from swpy import swconst as _c
from swpy.build import FeatureError

KINDS = {"animation": 1, "basic": 2, "analysis": 4}     # swMotionStudyType_e
_MODEL_TAB = "Model"


def _manager(model):
    if not model.is_assembly:
        raise TypeError("motion studies need an assembly")
    msm = model.doc.Extension.GetMotionStudyManager()
    if msm is None:
        raise FeatureError("no motion study manager for this document")
    return msm


def motion_studies(model):
    """Names of the assembly's motion studies."""
    return list(_manager(model).GetMotionStudyNames() or [])


def motion_study(model, name=None, *, kind="basic"):
    """The motion study called name, or a new one (named name if given), activated with study type
    kind: 'basic' (Basic Motion), 'animation' or 'analysis' (Motion Analysis: SOLIDWORKS Motion
    add-in). A new study starts from the model's positions."""
    if kind not in KINDS:
        raise ValueError(f"unknown study kind {kind!r} (use {', '.join(KINDS)})")
    if name is not None and (not isinstance(name, str) or not name.strip() or name == _MODEL_TAB):
        raise ValueError(f"invalid study name {name!r}")
    msm = _manager(model)
    msm.ActivateMotionStudy(_MODEL_TAB)          # a study created inside another starts at its time
    if name is not None and name in (msm.GetMotionStudyNames() or []):
        study, created = msm.GetMotionStudy(name), False
    else:
        study, created = msm.CreateMotionStudy(), True
        if study is None:
            raise FeatureError("cannot create a motion study")
        if name is not None:
            study.Name = name
    study.Activate()
    study.StudyType = KINDS[kind]
    if study.StudyType != KINDS[kind]:
        if created:
            msm.ActivateMotionStudy(_MODEL_TAB)
            msm.DeleteMotionStudy(study.Name)
        raise FeatureError(f"study type {kind!r} is not available"
                           + (" (Motion Analysis needs the SOLIDWORKS Motion add-in)" if kind == "analysis" else ""))
    return MotionStudy(model, msm, study)


class MotionStudy:
    """One motion study of an assembly (see `motion_study`). Times in s, lengths in m, angles in rad."""

    def __init__(self, model, manager, study):
        self.model = model
        self._msm = manager
        self.study = study

    @property
    def name(self):
        return self.study.Name

    def _activate(self):
        if not self.study.IsActive:
            self.study.Activate()

    @property
    def duration(self):
        return self.study.GetDuration()

    @duration.setter
    def duration(self, seconds):
        if not (isinstance(seconds, (int, float)) and math.isfinite(seconds) and seconds > 0):
            raise ValueError("duration must be a positive number of seconds")
        self._activate()
        self.study.SetDuration(float(seconds))
        if abs(self.study.GetDuration() - seconds) > 1e-9:
            raise FeatureError(f"cannot set the duration to {seconds} s")

    def motors(self):
        """The study's motor features."""
        return [f for f in (self.study.GetMotionFeatures() or [])
                if f.GetTypeName2() in ("AEMRotationalMotor", "AEMLinearMotor")]

    def motor(self, face, speed=None, *, linear=False, distance=None, start=0.0, duration=None,
              amplitude=None, frequency=None, reverse=False, direction=None):
        """Rotary motor (about the axis of a cylindrical face, edge or axis) or linear motor
        (linear=True, along it or a planar face's normal) on the component owning face. One of:
        speed (rad/s or m/s, constant); distance with duration (from `start`, `distance` further after
        `duration` s, then stops); amplitude with frequency (Hz: swings between 0 and amplitude, back
        at 0 every period). Basic Motion integrates the motion (16 frames/s): constant speeds are
        followed to ~1e-5 and a distance motor's end point too; an oscillating motor comes back to
        within ~0.01 of 0; positions in between follow Basic Motion's own profile and vary from one
        calculation to the next. reverse turns the
        other way; direction is another face, edge or axis for the direction. Returns the motor."""
        modes = [speed is not None, distance is not None, amplitude is not None]
        if sum(modes) != 1:
            raise ValueError("give one of speed, distance (with duration) or amplitude (with frequency)")
        if distance is not None and not (duration is not None and duration > 0 and start >= 0):
            raise ValueError("a distance motor needs duration > 0 and start >= 0")
        if amplitude is not None and not (frequency is not None and frequency > 0):
            raise ValueError("an oscillating motor needs frequency > 0")
        if (duration is not None and distance is None) or (frequency is not None and amplitude is None):
            raise ValueError("duration goes with distance, frequency with amplitude")
        for value in (speed, distance, amplitude):
            if value is not None and not (isinstance(value, (int, float)) and math.isfinite(value) and value != 0):
                raise ValueError("speed, distance and amplitude must be non-zero numbers")
        if face is None:
            raise ValueError("a motor needs a face, edge or axis on a component")
        self._activate()
        kind = (_c.swFeatureNameID_e.swFmAEMLinearMotor if linear
                else _c.swFeatureNameID_e.swFmAEMRotationalMotor)
        data = self.study.CreateDefinition(kind)
        if data is None:
            raise FeatureError("motor definition failed (is the study active?)")
        data.Location = face
        data.DirectionReference = direction if direction is not None else face
        if speed is not None:
            data.ConstantSpeedMotor(float(speed))
        elif distance is not None:
            data.DistanceMotor(float(distance), float(start), float(duration))
        else:
            data.OscillatingMotor(float(amplitude), float(frequency))
        data.ReverseDirection = bool(reverse)
        before = {f.Name for f in self.motors()}
        feature = self.study.CreateFeature(data)
        added = [f for f in self.motors() if f.Name not in before]
        # For a study's later motors CreateFeature returns None or an earlier motor although it makes
        # the new one; GetMotionFeatures may not list a new study's first motor yet
        if added:
            return added[-1]
        if feature is None:
            raise FeatureError("motor failed: the face, edge or axis must belong to a movable component")
        return feature

    def calculate(self):
        """Run the study over its duration."""
        self._activate()
        if not self.study.Calculate():
            raise FeatureError(f"motion study {self.name} did not calculate")

    def poses(self, times, components=None):
        """[{"time", "transforms": {name: Transform2 ArrayData}}] at each time (s, within the
        duration) for components (names or components; default: all) - calculate() first. The
        study is left at the last time."""
        from swpy import assembly
        times = [float(t) for t in times]
        end = self.duration
        if any(not 0 <= t <= end + 1e-12 for t in times):
            raise ValueError(f"times must lie within the study's duration 0..{end} s")
        wanted = (assembly.components(self.model, top_level=False) if components is None else
                  [assembly.component(self.model, c) if isinstance(c, str) else c for c in components])
        if any(c is None for c in wanted):
            raise ValueError(f"no component among {list(components)}")
        self._activate()
        out = []
        for t in times:
            self.study.SetTime(t)                  # returns False when the time does not change
            if abs(self.study.GetTime() - t) > 1e-9:
                raise FeatureError(f"cannot move the study to {t} s")
            out.append({"time": t, "transforms": {c.Name2: list(c.Transform2.ArrayData) for c in wanted}})
        return out

    def close(self):
        """Back to the Model tab: the components return to their model positions."""
        self._msm.ActivateMotionStudy(_MODEL_TAB)

    def delete(self):
        """Close and delete the study."""
        name = self.name
        self.close()
        if not self._msm.DeleteMotionStudy(name):
            raise FeatureError(f"cannot delete motion study {name}")


def rotation_about(transform0, transform1, axis):
    """Signed angle (rad, in -pi..pi) a component turned about the unit vector axis between two
    Transform2 ArrayData (rotation rows first)."""
    ax = [float(v) for v in axis]
    n = math.sqrt(sum(v * v for v in ax))
    if n == 0:
        raise ValueError("axis must be a non-zero vector")
    ax = [v / n for v in ax]
    r0 = [transform0[0:3], transform0[3:6], transform0[6:9]]
    r1 = [transform1[0:3], transform1[3:6], transform1[6:9]]
    # relative rotation R = R0^T R1 in SOLIDWORKS' row convention; take a vector normal to the axis
    ref = [1.0, 0.0, 0.0] if abs(ax[0]) < 0.9 else [0.0, 1.0, 0.0]
    d = sum(a * b for a, b in zip(ref, ax))
    u = [r - d * a for r, a in zip(ref, ax)]

    def apply(rows, v):           # v (row vector) times rows
        return [sum(v[i] * rows[i][j] for i in range(3)) for j in range(3)]

    def inverse(rows, v):         # v times rows^T
        return [sum(v[j] * rows[i][j] for j in range(3)) for i in range(3)]
    w = apply(r1, inverse(r0, u))
    cross = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
    return math.atan2(sum(c * a for c, a in zip(cross, ax)), sum(a * b for a, b in zip(u, w)))


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
