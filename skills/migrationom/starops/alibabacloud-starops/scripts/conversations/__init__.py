"""Conversation package constants shared across actions and the entrypoint.

DEFAULT_EMPLOYEE is the digital employee used when a conversation does not supply
an employee name for a new/unknown thread. It is a default target, not a permission
grant or proof of cloud success; saved threads always retain their actual employee.
"""
DEFAULT_EMPLOYEE = "apsara-ops"
