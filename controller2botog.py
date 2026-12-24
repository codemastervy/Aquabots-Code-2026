"""
AquaBots ROV controller - PS4 pad -> serial -> Arduino Mega

Control scheme (original / "og"):
  Triggers              -> up (right) / down (left)
  Right stick vertical  -> forward / back
  Left stick horizontal -> turning

Triangle = full speed, Cross = slow. Everything else is in aquabots.py.
"""

from aquabots import main, original_scheme

if __name__ == "__main__":
    main(original_scheme, "Steer the AquaBots ROV with a PS4 pad (original controls).")
