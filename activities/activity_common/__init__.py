"""Shared runtime for the activity packages added in the 2026-12 expansion.

Each activity keeps its own manifest/plugin/client/templates/static and its
own protocol logic; this package only carries the common scheduler, plugin
factory and session helpers (COC3 / QWHD / Lingxi chat) so the packages do
not each re-implement persistence, write-intent and catch-up rules.
"""
