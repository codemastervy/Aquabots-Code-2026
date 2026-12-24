"""
AquaBots ROV controller - PS4 pad -> serial -> Arduino Mega

Control scheme (current):
  Left stick vertical    -> up / down (lift motors)
  Triggers               -> forward (right) / back (left)
  Right stick horizontal -> turning

Triangle = full speed, Cross = slow. Everything else is in aquabots.py.
"""

from aquabots import main, current_scheme

if __name__ == "__main__":
    main(current_scheme, "Steer the AquaBots ROV with a PS4 pad (current controls).")
