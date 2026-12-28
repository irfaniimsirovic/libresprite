#!/usr/bin/env python3
"""Libre Art's private service.

GET  art                      -> {"art": [...]} everything agents made
POST art {prompt, kind, tries, ...} -> starts one agent per try
POST art/<id>/remove
POST tools/draw               -> the agents' drawing tool (server/studio.py)
POST tools/paint              -> the agents' painting tool (server/paint.py)
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "server"))
import studio


def handle(request):
  route, body = f"{request['method']} {request['path'].strip('/')}", request["body"]
  if route == "GET art":
    return 200, studio.gallery()
  try:
    if route == "POST art" and isinstance(body, dict):
      return 200, studio.create(body)
    if route == "POST tools/draw":
      return 200, studio.draw(body["arguments"])
    if route == "POST tools/paint":
      import paint  # with its picture libraries, only when needed
      return 200, paint.paint(body["arguments"])
    match = re.fullmatch(r"POST art/([a-f0-9]{10})/remove", route)
    if match:
      return 200, studio.remove(match[1])
  except (studio.Problem, studio.ase.Unsupported) as problem:
    return 400, {"message": str(problem), "detail": str(problem)}
  return 404, {"message": "Not found."}


if __name__ == "__main__":
  status, answer = handle(json.load(sys.stdin))
  json.dump({"status": status, "body": answer, "headers": {"Cache-Control": "no-store"}}, sys.stdout)
