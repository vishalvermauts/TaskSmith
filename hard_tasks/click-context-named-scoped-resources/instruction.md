### Overview

Enhance Click's resource management on `click.Context` to support named resources with hierarchical scoping (`'context'`, `'parent'`, `'root'`), automatic deduplication, and resource lookup methods `get_resource` and `has_resource`.

### 1. `Context.with_resource` in `src/click/core.py`

Update `Context.with_resource` signature to:
```python
def with_resource(
    self,
    context_manager: AbstractContextManager[V],
    *,
    name: t.Optional[str] = None,
    scope: str = "context",
) -> V:
```

Behavior:
- `scope` controls which context in the hierarchy owns the resource:
  - `"context"`: target is `self` (current context).
  - `"parent"`: target is `self.parent`. If `self.parent is None` (i.e. called on a root context), raise `RuntimeError("Cannot register resource with scope='parent' on a root context.")`.
  - `"root"`: target is `self.find_root()`.
  - If `scope` is any other string, raise `ValueError(f"Invalid scope: {scope!r}. Expected 'context', 'parent', or 'root'.")`.
- Resource deduplication by `name`:
  - If `name` is provided and a resource with that `name` is already registered on the target context, `context_manager` must **not** be entered (`__enter__` is not called). The previously registered resource is returned immediately.
  - If `name` is provided and not yet registered on the target context, enter `context_manager` via the target context's exit stack, store it under `name` on the target context, and return the entered resource.
  - If `name is None`, enter `context_manager` via the target context's exit stack and return it without storing it in the named registry.

### 2. `Context.get_resource` and `Context.has_resource` in `src/click/core.py`

Add methods to `Context`:
```python
def get_resource(self, name: str, default: t.Any = None) -> t.Any:
    """Search for a registered resource by name starting from this
    context and moving up parent contexts. Returns default if not found.
    """

def has_resource(self, name: str) -> bool:
    """Check whether a registered resource with name exists in
    this context or any parent context.
    """
```
- `get_resource` searches for a registered resource with `name` starting on `self` and recursively traversing up parent contexts. If not found in any context in the hierarchy, it returns `default`.
- `has_resource` returns `True` if a registered resource with `name` exists on `self` or any parent context in the hierarchy, otherwise `False`.

### 3. Cleanup on Context Close

When a context tears down (via `ctx.close()` or when popped), all named resources registered on that context are cleared so they cannot be retrieved after context close. Resources registered on parent contexts remain active until their respective contexts close.
