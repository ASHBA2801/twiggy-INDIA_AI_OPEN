"""PROPOSED schema (documentation only; no models/migrations exist yet)."""

PROPOSED_SCHEMA: dict[str, dict] = {
    "users": {
        "columns": ["id PK", "email", "password_hash", "account_type", "is_active", "created_at", "updated_at"],
        "constraints": [
            "UNIQUE(email)",
            "CHECK(account_type IN ('CUSTOMER','RESTAURANT','DELIVERY_PARTNER'))",
        ],
    },
    "customer_profiles": {
        "columns": ["id PK", "user_id FK users.id", "diet", "default_budget", "created_at", "updated_at"],
        "constraints": ["UNIQUE(user_id)", "Allowed for every account type"],
    },
    "restaurant_memberships": {
        "columns": [
            "id PK", "user_id FK users.id", "restaurant_id FK restaurants.id",
            "membership_role", "is_active", "created_at", "updated_at",
        ],
        "constraints": [
            "UNIQUE(user_id, restaurant_id)",
            "CHECK(membership_role IN ('OWNER','HANDLER'))",
            "Service/trigger: user.account_type must be RESTAURANT (composite FK on (user_id, account_type) "
            "with a stored CHECK(account_type='RESTAURANT') column is the recommended DB enforcement)",
        ],
    },
    "delivery_partner_profiles": {
        "columns": ["id PK", "user_id FK users.id", "availability_status", "created_at", "updated_at"],
        "constraints": [
            "UNIQUE(user_id)",
            "Service/trigger: user.account_type must be DELIVERY_PARTNER (same composite-FK technique)",
        ],
    },
    "delivery_assignments": {
        "columns": [
            "id PK", "order_id FK orders.id", "delivery_partner_id FK delivery_partner_profiles.id",
            "status", "assigned_at", "picked_up_at", "delivered_at",
        ],
        "constraints": ["UNIQUE(order_id) for active assignment"],
    },
    "workspace_preferences": {
        "columns": ["user_id PK FK users.id", "last_active_workspace", "updated_at"],
        "constraints": [
            "CHECK(last_active_workspace IN ('CUSTOMER','RESTAURANT','DELIVERY'))",
            "UI preference only; revalidated against account type on every read",
        ],
    },
}
