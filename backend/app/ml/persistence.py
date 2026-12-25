"""Saving and loading fitted models.

pickle and joblib can run any code while loading, so they are not used. skops rebuilds only
types it is told to trust, and a checksum shows that the stored bytes are unchanged.
"""

import hashlib
from importlib.metadata import version

import skops.io

# Everything else in our models is trusted by skops itself
TRUSTED = {
    "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
    "sklearn.tree._tree.Tree",
}
LIBRARIES = ("scikit-learn", "numpy", "pandas", "skops")


class ModelLoadError(ValueError):
    """The stored model cannot be used. Training again replaces it."""


def library_versions() -> dict[str, str]:
    return {name: version(name) for name in LIBRARIES}


def dump(payload: dict) -> tuple[bytes, str]:
    data = skops.io.dumps(payload)
    return data, hashlib.sha256(data).hexdigest()


def load(data: bytes, checksum: str, trained_with: dict[str, str]) -> dict:
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ModelLoadError("The stored model is damaged. Train it again.")
    # A fitted model is only guaranteed to behave the same in the version that made it
    if trained_with.get("scikit-learn") != version("scikit-learn"):
        raise ModelLoadError("The model was trained with another library version. Train it again.")
    try:
        unknown = set(skops.io.get_untrusted_types(data=data))
        if unknown - TRUSTED:
            raise ModelLoadError("The stored model contains unexpected content.")
        return skops.io.loads(data, trusted=sorted(unknown))
    except ModelLoadError:
        raise
    except Exception as error:  # A broken file can fail in many ways
        raise ModelLoadError("The stored model cannot be read. Train it again.") from error
