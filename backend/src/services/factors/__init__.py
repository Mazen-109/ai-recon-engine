"""Spec 005 — second factors: enrollment, the second step of sign-in, re-confirmation.

One package beside Spec 001's authentication services rather than inside them, so the
single place a code is checked (`verification.py`) is obvious, and the rules it enforces
(the throttle before the comparison, single use, uniform failure) cannot drift between the
sign-in path and the re-confirmation path.
"""
