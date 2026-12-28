"""Runs one tool of the free agent-sprite-forge kit: forge.py <skill>/<tool> args."""
import importlib, sys

KIT = "/data/libresprite/forge/skills"

if __name__ == "__main__":
  skill, name = sys.argv[1].split("/")
  sys.path.insert(0, f"{KIT}/{skill}/scripts")
  tool = importlib.import_module(name)
  if name == "pixel_look":
    tool.MIN_CELL = 5  # today's painter keeps squares this small clean; the kit assumes 8
  sys.argv = [name + ".py", *sys.argv[2:]]
  sys.exit(tool.main())
