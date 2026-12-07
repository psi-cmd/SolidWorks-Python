"""Motion studies: motors, gravity, forces, springs, calculation, component poses over time, and
(Motion Analysis) velocities and mate loads at the end or at every solver step. Used through
`Model.motion_study`.

    study = asm.motion_study("Spin")                 # a new study (or the existing one of that name)
    study.motor(face, 10.0)                          # rotary motor, 10 rad/s about the face's axis
    study.duration = 1.0
    study.calculate()
    for pose in study.poses([0, 0.5, 1.0], [rotor]):
        print(pose["time"], pose["transforms"]["rotor-1"])
    study.close()                                    # back to the Model tab (components return)

Poses come from the component transforms at each output frame (Basic Motion 16, Motion Analysis 25
frames/s). Motion Analysis (kind='analysis') needs the SOLIDWORKS Motion add-in loaded. Its results
object ignores the time it is given: after a calculation it gives the end of the study (`end_state`,
`mate_load`); during one, the current solver step, which `history` records. In Basic Motion the
results object reads zeros.
"""
import math

from swpy import swconst as _c
from swpy.build import FeatureError

KINDS = {"animation": 1, "basic": 2, "analysis": 4}     # swMotionStudyType_e
_MODEL_TAB = "Model"
_KIND_NAMES = {v: k for k, v in KINDS.items()}
GRAVITY = {"x": (0, False), "-x": (0, True), "y": (1, False), "-y": (1, True), "z": (2, False), "-z": (2, True)}
_MOTORS = ("AEMRotationalMotor", "AEMLinearMotor")
_RAD = math.pi / 180                                    # angular results come in degrees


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
                           + (" (Motion Analysis needs the SOLIDWORKS Motion add-in loaded: Tools > Add-Ins)"
                              if kind == "analysis" else ""))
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

    @property
    def kind(self):
        """'basic', 'animation' or 'analysis'."""
        return _KIND_NAMES.get(self.study.StudyType, str(self.study.StudyType))

    @property
    def frame_rate(self):
        """Output frames per second; poses snap down to frames."""
        return self.study.GetProperties(self.study.StudyType).GetFrameRate()

    def _activate(self):
        if not self.study.IsActive:
            self.study.Activate()

    def _create(self, data, types, what):
        """Create a simulation feature; the new one is found by name (CreateFeature returns None or an
        earlier feature for a study's later features, and GetMotionFeatures may miss a new study's
        first one - the return value is the fallback)."""
        before = {f.Name for f in (self.study.GetMotionFeatures() or [])}
        feature = self.study.CreateFeature(data)
        added = [f for f in (self.study.GetMotionFeatures() or [])
                 if f.Name not in before and f.GetTypeName2() in types]
        if added:
            return added[-1]
        if feature is None:
            raise FeatureError(f"{what} failed")
        return feature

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
        return [f for f in (self.study.GetMotionFeatures() or []) if f.GetTypeName2() in _MOTORS]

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
        return self._create(data, _MOTORS, "motor (the face, edge or axis must belong to a movable component)")

    def gravity(self, direction="-z", strength=9.80665):
        """Gravity along an assembly axis ('x', '-x', 'y', '-y', 'z', '-z'), strength in m/s2."""
        if direction not in GRAVITY:
            raise ValueError(f"unknown gravity direction {direction!r} (use {', '.join(GRAVITY)})")
        if not (isinstance(strength, (int, float)) and math.isfinite(strength) and strength > 0):
            raise ValueError("strength must be a positive number (m/s2)")
        self._activate()
        data = self.study.CreateDefinition(_c.swFeatureNameID_e.swFmAEMGravity)
        if data is None:
            raise FeatureError("gravity definition failed (is the study active?)")
        data.Axis, data.ReverseDirection = GRAVITY[direction]
        data.Strength = float(strength)
        return self._create(data, ("AEMGravity",), "gravity")

    def force(self, face, magnitude, *, torque=False, direction=None, reverse=False):
        """Constant action-only force (N) at face along its normal or axis, or a torque (N m, torque=True)
        about it, on the component owning face. direction: another face, edge or axis for the
        direction; reverse flips it. Motion Analysis only."""
        if not (isinstance(magnitude, (int, float)) and math.isfinite(magnitude) and magnitude != 0):
            raise ValueError("magnitude must be a non-zero number")
        if face is None:
            raise ValueError("a force needs a face, edge or axis on a component")
        self._activate()
        kind = _c.swFeatureNameID_e.swFmAEMTorque if torque else _c.swFeatureNameID_e.swFmAEMLinearForce
        data = self.study.CreateDefinition(kind)
        if data is None:
            raise FeatureError("force definition failed (is the study active?)")
        data.ActionType = _c.swSimulationForceActionType_e.swSimulationForceAction_ActionOnly
        data.ForceFunctionType = _c.swSimulationForceFunctionType_e.swSimulationForceFunction_Constant
        data.ActionLocation = face
        data.ActionDirection = direction if direction is not None else face
        data.FunctionConstantValue = float(magnitude)
        data.ReverseDirection = bool(reverse)
        return self._create(data, ("AEMTorque",) if torque else ("AEMLinearForce",),
                            "torque" if torque else "force")

    def spring(self, end1, end2, stiffness, free_length):
        """Linear spring (stiffness N/m, free_length m) between two faces, edges or vertices on
        different components; it pushes or pulls along the line between them by stiffness times the
        difference between their distance and free_length. Motion Analysis follows the spring exactly;
        Basic Motion only roughly (about 10 % off over a period). Returns the spring."""
        for value, what in ((stiffness, "stiffness"), (free_length, "free_length")):
            if not (isinstance(value, (int, float)) and math.isfinite(value) and value > 0):
                raise ValueError(f"{what} must be a positive number")
        if end1 is None or end2 is None:
            raise ValueError("a spring needs two faces, edges or vertices")
        self._activate()
        analysis = self.kind == "analysis"
        # Motion Analysis takes the coiled spring (its coil sizes only draw it; BaseComponent, if set,
        # makes it do nothing); Basic Motion moves only with the plain linear spring
        kind = (_c.swFeatureNameID_e.swFmAEMLinearMotionSpring if analysis
                else _c.swFeatureNameID_e.swFmAEMLinearSpring)
        data = self.study.CreateDefinition(kind)
        if data is None:
            raise FeatureError("spring definition failed (is the study active?)")
        data.SetEndPoints(end1, end2)
        if analysis:
            data.CoilDiameter, data.NumberOfCoils, data.WireDiameter = 0.0102, 3, 0.00152
        data.SpringConstant = float(stiffness)
        data.FreeLength = float(free_length)
        return self._create(data, ("AEMLinearSpring",), "spring")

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
        fps = self.frame_rate
        out = []
        for t in times:
            # SetTime shows the last output frame at or before t (and GetTime still says t)
            frame = math.floor(t * fps + 1e-9) / fps
            self.study.SetTime(frame)              # returns False when the time does not change
            if abs(self.study.GetTime() - frame) > 1e-9:
                raise FeatureError(f"cannot move the study to {frame} s")
            out.append({"time": frame, "transforms": {c.Name2: list(c.Transform2.ArrayData) for c in wanted}})
        return out

    def _results(self):
        if self.kind != "analysis":
            raise FeatureError("results need a Motion Analysis study (kind='analysis'); Basic Motion reads zeros")
        results = self.study.GetResults(self.study.StudyType)
        if results is None:
            raise FeatureError("no results: calculate() first")
        return results

    def _component(self, component):
        from swpy import assembly
        if isinstance(component, str):
            name, component = component, assembly.component(self.model, component)
            if component is None:
                raise ValueError(f"no component {name!r}")
        if component is None or "IComponent2" not in getattr(component, "interfaces", ()):
            raise ValueError("expected a component or a component name")
        return component

    @staticmethod
    def _mate(mate):
        if mate is None or "IFeature" not in getattr(mate, "interfaces", ()):
            raise ValueError("expected a mate feature")
        return mate

    @staticmethod
    def _state(results, t, component):
        def get(method, scale=1.0):
            value = getattr(results, method)(t, component)
            return None if value is None else [x * scale for x in value.ArrayData]
        return {"position": get("GetCMPosition"), "velocity": get("GetLinearVelocity"),
                "acceleration": get("GetLinearAcceleration"), "angular_velocity": get("GetAngularVelocity", _RAD),
                "angular_acceleration": get("GetAngularAcceleration", _RAD),
                "euler_angles": get("GetEulerAngles", _RAD)}

    @staticmethod
    def _load(results, t, mate):
        force, torque = results.GetForceFromMate(t, mate), results.GetTorqueFromMate(t, mate)
        return {"force": None if force is None else list(force.ArrayData),
                "torque": None if torque is None else list(torque.ArrayData)}

    def end_state(self, component):
        """The component at the end of the study (Motion Analysis): {"position" (centre of mass, m),
        "velocity" (m/s), "acceleration" (m/s2), "angular_velocity" (rad/s), "angular_acceleration"
        (rad/s2), "euler_angles" (rad)}. The native results take a time but give the end values
        whatever it is; history() records every step."""
        component = self._component(component)
        return self._state(self._results(), self.duration, component)

    def mate_load(self, mate):
        """Reaction of a mate at the end of the study (Motion Analysis): {"force" (N), "torque" (N m,
        about the assembly origin)}, as SOLIDWORKS reports them."""
        mate = self._mate(mate)
        return self._load(self._results(), self.duration, mate)

    def history(self, components=(), mates=()):
        """Calculate (Motion Analysis) and record every solver step: [{"time", "components": {name:
        state as in end_state}, "mates": {name: load as in mate_load}}]. The steps come about 600 a
        second, finer than the output frames. The native results give the current
        step only while the calculation runs, so they are read from its step event."""
        if self.kind != "analysis":
            raise FeatureError("history needs a Motion Analysis study (kind='analysis')")
        wanted = [self._component(c) for c in components]
        loads = [self._mate(m) for m in mates]
        if not wanted and not loads:
            raise ValueError("give components and/or mates to record")
        import SolidWorks.Interop.swmotionstudy as _msi
        from swpy.com import unwrap
        self._activate()
        rows, errors = [], []

        def on_step(t):
            try:
                results = self.study.GetResults(self.study.StudyType)
                rows.append({"time": t,
                             "components": {c.Name2: self._state(results, t, c) for c in wanted},
                             "mates": {m.Name: self._load(results, t, m) for m in loads}})
            except Exception as e:                  # never raise into SOLIDWORKS' solver
                errors.append(e)
            return 0
        events = _msi.DMotionStudyEvents_Event(unwrap(self.study))
        handler = _msi.DMotionStudyEvents_OutputTimeStepChangeNotifyEventHandler(on_step)
        events.OutputTimeStepChangeNotify += handler
        fire = self.study.GetFireOutputTimeStepEvents()
        self.study.SetFireOutputTimeStepEvents(True)   # left False, the step event does not come
        try:
            self.calculate()
        finally:
            events.OutputTimeStepChangeNotify -= handler
            self.study.SetFireOutputTimeStepEvents(fire)
        if errors:
            raise FeatureError(f"reading the results at a step failed: {errors[0]}") from errors[0]
        if not rows:
            raise FeatureError("the calculation reported no steps")
        return rows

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
