"""What the test scripts share: folders, a64dbg.py and sweep.py as modules."""
import importlib.util
import os

HOST = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(HOST))
TEST = os.path.join(HOST, 'test')
WORK = os.environ.get('A64TEST', '/tmp/a64test')


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HOST, name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sweep = load('sweep')
dbg = sweep.dbg


def folder(arg):
    """f1 or a path."""
    return arg if os.path.isdir(arg) else os.path.join(WORK, arg)


def text(d, name='Terminal'):
    """Text of the first task whose name starts so, without DolDoc commands."""
    import re
    g = sweep.Guest(d)
    c = g.core()
    off = {m[0]: m[1] for m in c.members(c.classes['CTask'])}
    for t in c.tasks():
        if (c.cstr(t + off['task_name']) or '').startswith(name):
            return re.sub(r'\$[A-Z]+(,[^$]*)?\$', '', g.text(t))
    return ''
