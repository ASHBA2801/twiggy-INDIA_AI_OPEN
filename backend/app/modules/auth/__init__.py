"""Authentication module (login/registration/token issuance are PLANNED).

Public registration always creates CUSTOMER accounts; the request schema has no
account_type field and rejects unknown fields.
"""
