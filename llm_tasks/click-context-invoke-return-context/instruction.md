In `src/click/core.py`, update `Context.invoke` to support an opt-in keyword-only parameter `return_context: bool = False`.

### Updated Signature

```python
def invoke(
    self,
    callback: Command | t.Callable[..., V],
    /,
    *args: t.Any,
    return_context: bool = False,
    **kwargs: t.Any,
) -> t.Any | V:
```

### Behavior

- `return_context` must be accepted as a keyword-only argument placed between `*args` and `**kwargs` so that it is captured by `invoke` and NOT forwarded in `kwargs` to `callback` or added to `ctx.params`.
- When `return_context` is `False` (the default), `invoke` preserves its existing behavior and returns only the callback's return value.
- When `return_context` is `True`, `invoke` returns a 2-tuple `(result, ctx)`:
  - `result` is the value returned by `callback(*args, **kwargs)`.
  - `ctx` is the `Context` used during invocation: if `callback` is a `Command`, `ctx` is the newly created sub-context (with `ctx.params` updated with arguments and defaults, `ctx.command` set to the command, and `ctx.parent` set to `self`); if `callback` is a plain callable, `ctx` is `self`.
