"""Application composition: the one generic kernel with its built-in registry."""

from .kernel import Kernel, KernelError

StoreError = KernelError


class Store(Kernel):
    def __init__(self, data_dir, public_url="http://127.0.0.1:8765", *, registry=None):
        if registry is None:
            from .registry import default_registry

            registry = default_registry()
        super().__init__(data_dir, public_url, registry=registry)
