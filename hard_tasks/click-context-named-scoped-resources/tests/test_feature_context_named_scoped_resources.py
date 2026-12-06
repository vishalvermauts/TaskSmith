import contextlib
import pytest
import click


class ResourceTracker:
    def __init__(self, value):
        self.value = value
        self.entered = 0
        self.exited = 0

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.exited += 1


def test_named_resource_registration_and_lookup():
    cmd = click.Command("test")
    ctx = click.Context(cmd)
    res = ResourceTracker("db_conn")

    assert not ctx.has_resource("db")
    assert ctx.get_resource("db") is None
    assert ctx.get_resource("db", default=42) == 42

    registered = ctx.with_resource(res, name="db")
    assert registered is res
    assert res.entered == 1
    assert ctx.has_resource("db")
    assert ctx.get_resource("db") is res

    ctx.close()
    assert res.exited == 1
    assert not ctx.has_resource("db")
    assert ctx.get_resource("db") is None


def test_named_resource_deduplication():
    cmd = click.Command("test")
    ctx = click.Context(cmd)
    res1 = ResourceTracker("first")
    res2 = ResourceTracker("second")

    ret1 = ctx.with_resource(res1, name="shared")
    assert ret1 is res1
    assert res1.entered == 1

    ret2 = ctx.with_resource(res2, name="shared")
    assert ret2 is res1
    assert res2.entered == 0

    ctx.close()
    assert res1.exited == 1
    assert res2.exited == 0


def test_resource_scoping_parent_and_root():
    root_cmd = click.Group("root")
    sub_cmd = click.Group("sub")
    leaf_cmd = click.Command("leaf")

    root_ctx = click.Context(root_cmd)
    sub_ctx = click.Context(sub_cmd, parent=root_ctx)
    leaf_ctx = click.Context(leaf_cmd, parent=sub_ctx)

    # Test invalid scope
    with pytest.raises(ValueError, match="Invalid scope: 'unknown'"):
        leaf_ctx.with_resource(ResourceTracker("bad"), scope="unknown")

    # Test parent scope on root context raises RuntimeError
    with pytest.raises(RuntimeError, match="Cannot register resource with scope='parent' on a root context"):
        root_ctx.with_resource(ResourceTracker("err"), scope="parent")

    # Register on parent from leaf -> should register on sub_ctx
    res_parent = ResourceTracker("parent_val")
    ret_parent = leaf_ctx.with_resource(res_parent, name="sub_res", scope="parent")
    assert ret_parent is res_parent
    assert res_parent.entered == 1
    assert sub_ctx.has_resource("sub_res")
    assert leaf_ctx.has_resource("sub_res")
    assert not root_ctx.has_resource("sub_res")

    # Register on root from leaf -> should register on root_ctx
    res_root = ResourceTracker("root_val")
    ret_root = leaf_ctx.with_resource(res_root, name="root_res", scope="root")
    assert ret_root is res_root
    assert res_root.entered == 1
    assert root_ctx.has_resource("root_res")
    assert sub_ctx.has_resource("root_res")
    assert leaf_ctx.has_resource("root_res")
    assert leaf_ctx.get_resource("root_res") is res_root

    # Closing leaf should not close sub or root resources
    leaf_ctx.close()
    assert res_parent.exited == 0
    assert res_root.exited == 0

    # Closing sub closes parent resource
    sub_ctx.close()
    assert res_parent.exited == 1
    assert res_root.exited == 0

    # Closing root closes root resource
    root_ctx.close()
    assert res_root.exited == 1


def test_unnamed_resource_backward_compatibility():
    cmd = click.Command("test")
    ctx = click.Context(cmd)
    res = ResourceTracker("unnamed")

    ret = ctx.with_resource(res)
    assert ret is res
    assert res.entered == 1
    assert not ctx.has_resource("unnamed")

    ctx.close()
    assert res.exited == 1


def test_get_resource_docstring():
    doc = click.Context.get_resource.__doc__
    assert doc is not None
    assert "context and moving up parent contexts" in doc
