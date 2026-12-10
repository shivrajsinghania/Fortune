import importlib.util
import os
import sys

# When a WSGI/ASGI runner (e.g. Vercel's Python runtime) imports `app.py` as
# module `"app"`, it shadows the `app/` package in `sys.modules`. Load the
# `app/` package explicitly so `from app import ...` resolves to `app/__init__.py`.
_pkg_init = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", "__init__.py")
if __name__ == "app" and not hasattr(sys.modules.get("app"), "__path__"):
    _spec = importlib.util.spec_from_file_location(
        "app",
        _pkg_init,
        submodule_search_locations=[os.path.dirname(_pkg_init)],
    )
    _pkg = importlib.util.module_from_spec(_spec)
    sys.modules["app"] = _pkg
    _spec.loader.exec_module(_pkg)

from app import create_app, socketio

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    socketio.run(app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True)
