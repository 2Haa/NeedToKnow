"""The original B1 tests exercise the historical in-process fixture only."""
import os
os.environ['MEDSHIELD_UNSAFE_TEST_ONLY']='1'
