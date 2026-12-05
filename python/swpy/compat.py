"""Small SolidWorks interoperability helpers, independent of Host transport."""
from contextlib import contextmanager

from System import Array, Byte
from swpy.com import dispatch_array


class PersistentReference:
    """A document-scoped native persistent ID; resolve after model changes."""

    def __init__(self, doc, entity):
        self.doc = doc
        ref = doc.Extension.GetPersistReference3(entity)
        if not ref:
            raise ValueError("SOLIDWORKS did not return a persistent reference for this object")
        self.bytes = bytes(ref)

    @classmethod
    def from_bytes(cls, doc, data):
        """Bind a previously serialized ID to the same reopened document."""
        ref = cls.__new__(cls)
        ref.doc = doc
        ref.bytes = bytes(data)
        if not ref.bytes:
            raise ValueError("persistent reference cannot be empty")
        return ref

    def same_as(self, other):
        """Compare native ID semantics within the same document, not byte equality."""
        if self.doc != other.doc:
            raise ValueError("persistent references must belong to the same document")
        return bool(self.doc.Extension.IsSamePersistentID(
            Array[Byte](list(self.bytes)), Array[Byte](list(other.bytes))))

    def resolve(self):
        obj, status = self.doc.Extension.GetObjectByPersistReference3(Array[Byte](list(self.bytes)))
        if obj is None or int(status) != 0:
            raise RuntimeError(f"Persistent reference could not be resolved (SOLIDWORKS status {status})")
        return obj


def safe_entity(entity):
    """Native IEntity safe reference (survives rebuilds when the entity survives)."""
    result = entity.GetSafeEntity()
    if result is None:
        raise RuntimeError("SOLIDWORKS could not create a safe entity reference")
    return result


@contextmanager
def selection_scope(doc, entities=(), select_data=None, *, application=None):
    """Suspend the user's selection; restore it even on an exception.

    Uses a system selection list, not a visible UI selection.
    """
    if application is None:
        from swpy._host import _sw
        application = _sw
    major = int(str(application.RevisionNumber()).split(".")[0])
    manager = doc.SelectionManager
    manager.SuspendSelectionList()
    try:
        entities = list(entities)
        if entities:
            count = manager.AddSelectionListObjects(dispatch_array(entities), select_data)
            if int(count) != len(entities):
                raise RuntimeError(f"SOLIDWORKS selected {count} of {len(entities)} entities")
        yield manager
    finally:
        if major >= 28:  # SOLIDWORKS 2020+
            manager.ResumeSelectionList2(False)
        else:
            manager.ResumeSelectionList()
