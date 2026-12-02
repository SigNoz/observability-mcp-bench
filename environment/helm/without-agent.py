"""Load the pinned demo's HTTP traffic, excluding its LLM agent task."""
import runpy

_upstream = runpy.run_path("/usr/src/app/locustfile.py")
WebsiteUser = _upstream["WebsiteUser"]
_before = len(WebsiteUser.tasks)
WebsiteUser.tasks = [task for task in WebsiteUser.tasks if task.__name__ != "ask_agent"]
if len(WebsiteUser.tasks) != _before - 3:
    raise RuntimeError("Pinned demo ask_agent task changed; review the workload")
