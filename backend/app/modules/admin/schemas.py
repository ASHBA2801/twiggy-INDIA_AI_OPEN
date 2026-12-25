"""Explicit platform admin request and response models."""

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.core.permissions import AccountType, RestaurantMembershipRole
from app.modules.support.service import SupportIssueCategory, SupportResolutionType, SupportTicketStatus

Item = TypeVar("Item")


class AdminAccess(BaseModel):
    is_admin: bool


class AdminPage(BaseModel, Generic[Item]):
    items: list[Item]
    total: int
    page: int
    page_size: int


class AdminUser(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str = ""
    account_type: AccountType
    is_active: bool
    is_admin: bool
    created_at: str
    updated_at: str


class CreateAdminUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(default="", max_length=32)
    account_type: AccountType = AccountType.CUSTOMER
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: StrictBool = True
    restaurant_id: str | None = Field(default=None, max_length=120)
    membership_role: RestaurantMembershipRole = RestaurantMembershipRole.OWNER
    station_label: str = Field(default="", max_length=80)
    vehicle_label: str = Field(default="", max_length=80)


class CreateAdminUserResponse(BaseModel):
    user: AdminUser
    temporary_password: str


class UpdateAdminUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateAdminUser":
        if (
            self.is_active is None
            and self.full_name is None
            and self.email is None
            and self.phone is None
            and self.temporary_password is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class DeleteAdminUserResponse(BaseModel):
    deleted: bool = True
    id: str


DeliveryPartnerAvailability = Literal["AVAILABLE", "BUSY", "NOT_AVAILABLE"]


class AdminDeliveryPartner(BaseModel):
    partner_id: str
    user_id: str
    display_name: str
    full_name: str
    email: str
    phone: str = ""
    vehicle_label: str
    rating: float
    rating_count: int
    availability_status: DeliveryPartnerAvailability
    is_active: bool
    is_admin: bool
    active_orders_count: int
    completed_deliveries_count: int
    total_payout_earned: int
    total_tips_earned: int
    today_deliveries_count: int = 0
    today_payout_due: int = 0
    today_tips_due: int = 0
    today_transfer_due: int = 0
    month_deliveries_count: int = 0
    month_payout_due: int = 0
    month_tips_due: int = 0
    month_transfer_due: int = 0
    location_updated_at: str | None = None
    created_at: str
    updated_at: str


class CreateAdminDeliveryPartner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    phone: str = Field(default="", max_length=32)
    vehicle_label: str = Field(default="Two-Wheeler", min_length=1, max_length=80)
    availability_status: Literal["AVAILABLE", "NOT_AVAILABLE"] = "NOT_AVAILABLE"
    is_active: StrictBool = True
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


class CreateAdminDeliveryPartnerResponse(BaseModel):
    partner: AdminDeliveryPartner
    temporary_password: str


class UpdateAdminDeliveryPartner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    vehicle_label: str | None = Field(default=None, min_length=1, max_length=80)
    availability_status: Literal["AVAILABLE", "NOT_AVAILABLE"] | None = None
    is_active: StrictBool | None = None
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateAdminDeliveryPartner":
        if (
            self.full_name is None
            and self.display_name is None
            and self.email is None
            and self.phone is None
            and self.vehicle_label is None
            and self.availability_status is None
            and self.is_active is None
            and self.temporary_password is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class DeleteAdminDeliveryPartnerResponse(BaseModel):
    deleted: bool = True
    partner_id: str
    user_id: str


class AdminRestaurant(BaseModel):
    id: str
    name: str
    slug: str
    locality: str
    cuisine_tags: list[str]
    rating: float
    rating_count: int
    delivery_time_mins: int
    cost_for_two: int
    is_pure_veg: bool
    fssai_license: str
    offer_text: str
    is_open: bool
    commission_rate_pct: int
    prep_sla_mins: int
    users_count: int
    owners_count: int
    handlers_count: int


class AdminRestaurantUser(AdminUser):
    membership_id: str
    restaurant_id: str
    membership_role: RestaurantMembershipRole
    station_label: str
    membership_is_active: bool


class CreateAdminRestaurantWithOwner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=120)
    locality: str = Field(min_length=2, max_length=120)
    cuisine_tags: list[str] = Field(default_factory=lambda: ["Indian"])
    cost_for_two: int = Field(default=450, ge=100, le=10000)
    delivery_time_mins: int = Field(default=30, ge=10, le=120)
    is_pure_veg: StrictBool = False
    fssai_license: str = Field(default="", max_length=32)
    offer_text: str = Field(default="", max_length=120)
    commission_rate_pct: int = Field(default=12, ge=0, le=50)
    prep_sla_mins: int = Field(default=20, ge=5, le=90)
    is_open: StrictBool = True

    owner_full_name: str = Field(min_length=1, max_length=120)
    owner_email: str = Field(min_length=3, max_length=255)
    owner_phone: str = Field(default="", max_length=32)
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


class CreateAdminRestaurantWithOwnerResponse(BaseModel):
    restaurant: AdminRestaurant
    owner: AdminRestaurantUser
    temporary_password: str


class AdminReview(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    order_id: str | None
    user_id: str | None
    menu_item_id: str | None
    customer_name: str
    rating: int
    dish_highlight: str
    comment: str
    created_at: str


class AdminComplaint(BaseModel):
    id: str
    user_id: str
    order_id: str | None
    restaurant_id: str | None
    restaurant_name: str | None
    subject: str
    issue_category: SupportIssueCategory
    requested_resolution: SupportResolutionType
    status: SupportTicketStatus
    created_at: str
    updated_at: str


class UpdateAdminComplaint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["IN_REVIEW", "RESOLVED"]
    resolution_note: str = Field(default="", max_length=500)


class AdminHealth(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable"]
    uptime_seconds: int
    users_total: int | None = None
    users_active: int | None = None
    sessions_active: int | None = None
    restaurants_total: int | None = None
    delivery_partners_total: int | None = None
    delivery_partners_available: int | None = None
    orders_total: int | None = None
    reviews_total: int | None = None
    complaints_open: int | None = None
    complaints_in_review: int | None = None
    complaints_resolved: int | None = None


AuditPeriod = Literal["daily", "weekly", "monthly"]


class PartnerTransferWindow(BaseModel):
    deliveries_count: int
    delivery_payout: int
    tips: int
    total_transfer_due: int


class DeliveryPartnerPayoutRow(BaseModel):
    partner_id: str
    user_id: str
    display_name: str
    email: str
    vehicle_label: str
    availability_status: DeliveryPartnerAvailability
    is_active: bool
    eod_deliveries_count: int
    eod_payout: int
    eod_tips: int
    eod_transfer_due: int
    month_deliveries_count: int
    month_payout: int
    month_tips: int
    month_transfer_due: int


class AdminDeliveryPartnersPayoutSummary(BaseModel):
    business_date: str
    month: str
    partners_with_eod_due: int
    eod_deliveries_count: int
    eod_delivery_payouts: int
    eod_tips: int
    eod_total_transfer_due: int
    month_deliveries_count: int
    month_delivery_payouts: int
    month_tips: int
    month_total_transfer_due: int
    partner_eod_breakdown: list[DeliveryPartnerPayoutRow]


class PartnerOrderRating(BaseModel):
    review_id: str
    order_id: str | None
    restaurant_name: str
    customer_name: str
    rating: int
    comment: str
    created_at: str


class PartnerDeliveredOrder(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    customer_name: str
    drop_area: str
    item_count: int
    grand_total: int
    delivery_fee: int
    partner_payout_amount: int
    tip_amount: int
    total_payable: int
    payment_method: str
    placed_at: str
    picked_up_at: str | None = None
    delivered_at: str | None = None
    business_date: str


class AdminDeliveryPartnerDetail(BaseModel):
    partner: AdminDeliveryPartner
    business_date: str
    selected_month: str
    eod_summary: PartnerTransferWindow
    monthly_summary: PartnerTransferWindow
    all_time_summary: PartnerTransferWindow
    recent_ratings: list[PartnerOrderRating]
    delivered_orders: AdminPage[PartnerDeliveredOrder]


class BusinessFinancialSummary(BaseModel):
    total_orders: int
    delivered_orders: int
    active_orders: int
    cancelled_orders: int
    completion_rate_pct: float
    average_order_value: int
    gmv_total: int
    gross_food_sales: int
    total_discounts: int
    taxable_food_value: int
    gst_collected: int
    delivery_fees_collected: int
    platform_fees_collected: int
    restaurant_commission_revenue: int
    platform_gross_revenue: int
    platform_net_revenue: int
    hotel_owners_total_payable: int
    hotel_owners_credited: int
    hotel_owners_pending: int
    delivery_partners_total_payable: int
    delivery_partner_payouts: int
    delivery_partner_tips: int
    delivery_partners_eod_due: int


class AuditBucketRow(BaseModel):
    date: str
    delivered_orders: int
    cancelled_orders: int
    gmv_total: int
    platform_gross_revenue: int
    gst_collected: int
    hotel_owners_payable: int
    delivery_partners_payable: int


class RestaurantPayoutAuditRow(BaseModel):
    restaurant_id: str
    restaurant_name: str
    locality: str
    fssai_license: str
    commission_rate_pct: int
    delivered_orders: int
    gross_food_sales: int
    discounts: int
    taxable_food_value: int
    gst_collected: int
    commission_amount: int
    net_payable: int
    credited_amount: int
    pending_amount: int


class DeliveryPartnerPayoutAuditRow(BaseModel):
    partner_id: str
    display_name: str
    email: str
    vehicle_label: str
    rating: float
    rating_count: int
    delivered_orders: int
    delivery_payouts: int
    tips: int
    total_payable: int


class PaymentMethodBreakdown(BaseModel):
    method: str
    orders_count: int
    amount_total: int


class AdminBusinessStatistics(BaseModel):
    period: AuditPeriod
    period_label: str
    start_date: str
    end_date: str
    generated_at: str
    current_business_date: str
    summary: BusinessFinancialSummary
    timeline: list[AuditBucketRow]
    restaurant_payouts: list[RestaurantPayoutAuditRow]
    delivery_partner_payouts: list[DeliveryPartnerPayoutAuditRow]
    payment_methods: list[PaymentMethodBreakdown]


class AuditOrderEntry(BaseModel):
    order_id: str
    business_date: str
    delivered_at: str | None = None
    placed_at: str
    status: str
    restaurant_id: str
    restaurant_name: str
    customer_name: str
    partner_name: str | None = None
    payment_method: str
    item_total: int
    discount_amount: int
    taxable_food_value: int
    tax_amount: int
    delivery_fee: int
    platform_fee: int
    tip_amount: int
    grand_total: int
    commission_amount: int
    owner_net_payable: int
    owner_settlement_status: str
    partner_payout_amount: int


class AdminAuditReport(BaseModel):
    period: AuditPeriod
    period_label: str
    start_date: str
    end_date: str
    generated_at: str
    prepared_by_email: str
    prepared_by_name: str
    summary: BusinessFinancialSummary
    timeline: list[AuditBucketRow]
    restaurant_payouts: list[RestaurantPayoutAuditRow]
    delivery_partner_payouts: list[DeliveryPartnerPayoutAuditRow]
    orders: AdminPage[AuditOrderEntry]


class GstEntityInfo(BaseModel):
    legal_name: str
    trade_name: str
    state_name: str
    state_code: str
    gst_regime_note: str


class GstDocumentSummary(BaseModel):
    invoice_prefix: str
    delivered_invoices_count: int
    cancelled_orders_count: int
    first_invoice_id: str | None = None
    last_invoice_id: str | None = None


class GstTaxLine(BaseModel):
    sac_code: str
    description: str
    rate_pct: float
    orders_count: int
    taxable_value: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_tax: float


class GstRestaurantScheduleRow(BaseModel):
    restaurant_id: str
    restaurant_name: str
    locality: str
    fssai_license: str
    orders_count: int
    gross_value: int
    discounts: int
    taxable_value: int
    cgst_amount: float
    sgst_amount: float
    total_food_gst: float
    commission_amount: int
    net_payable_to_owner: int


class GstDailyRegisterRow(BaseModel):
    date: str
    orders_count: int
    taxable_value: int
    cgst_amount: float
    sgst_amount: float
    total_food_gst: float
    grand_total: int


class AdminGstFilingReport(BaseModel):
    month: str
    period_label: str
    start_date: str
    end_date: str
    generated_at: str
    prepared_by_email: str
    prepared_by_name: str
    entity: GstEntityInfo
    document_summary: GstDocumentSummary
    food_section_9_5: GstTaxLine
    platform_commission_service: GstTaxLine
    delivery_service: GstTaxLine
    exempt_tips_total: int
    combined_cgst: float
    combined_sgst: float
    combined_igst: float
    combined_total_gst: float
    hsn_sac_summary: list[GstTaxLine]
    restaurant_schedule: list[GstRestaurantScheduleRow]
    daily_register: list[GstDailyRegisterRow]
    tcs_note: str


AdminOrderStatus = Literal[
    "CONFIRMED",
    "PREPARING",
    "PACKED",
    "ORDER_READY",
    "PICKED_UP",
    "ON_THE_WAY",
    "DELIVERED",
    "CANCELLED",
]
AdminOrderInvoiceStatus = Literal["TAX_INVOICE_ISSUED", "PROFORMA", "VOID"]
AdminOrderPaymentStatus = Literal["PAID", "COLLECTED_ON_DELIVERY", "PENDING_COD", "VOID"]


class AdminOrderSummary(BaseModel):
    order_id: str
    invoice_number: str
    invoice_status: AdminOrderInvoiceStatus
    invoice_generated_at: str | None = None
    status: AdminOrderStatus
    dispatch_status: str
    settlement_status: str
    customer_id: str
    customer_name: str
    customer_email: str
    customer_phone: str = ""
    restaurant_id: str
    restaurant_name: str
    restaurant_locality: str
    handler_user_id: str | None = None
    handler_name: str | None = None
    handler_role: str | None = None
    handler_station: str | None = None
    delivery_partner_id: str | None = None
    delivery_partner_name: str | None = None
    delivery_partner_vehicle: str | None = None
    item_count: int
    item_total: int
    discount_amount: int
    tax_amount: int
    delivery_fee: int
    platform_fee: int
    tip_amount: int
    grand_total: int
    coupon_code: str | None = None
    payment_method: str
    transaction_id: str
    payment_status: AdminOrderPaymentStatus
    placed_at: str
    delivered_at: str | None = None
    estimated_delivery_mins: int
    total_duration_mins: int | None = None
    elapsed_mins: int | None = None
    prep_duration_mins: int | None = None
    delivery_duration_mins: int | None = None


class AdminOrdersOverviewSummary(BaseModel):
    total_orders: int
    active_orders: int
    delivered_orders: int
    cancelled_orders: int
    delivered_gmv: int
    avg_delivery_mins: float | None = None


class AdminOrdersListResponse(BaseModel):
    summary: AdminOrdersOverviewSummary
    orders: AdminPage[AdminOrderSummary]


class AdminOrderCustomer(BaseModel):
    id: str
    full_name: str
    email: str
    phone: str = ""
    address: dict[str, Any]


class AdminOrderRestaurant(BaseModel):
    id: str
    name: str
    locality: str
    fssai_license: str
    commission_rate_pct: int
    prep_sla_mins: int


class AdminOrderHandler(BaseModel):
    user_id: str
    full_name: str
    email: str
    phone: str = ""
    membership_role: str
    station_label: str = ""


class AdminOrderDeliveryPartner(BaseModel):
    partner_id: str
    user_id: str | None = None
    display_name: str
    full_name: str
    email: str
    phone: str = ""
    vehicle_label: str
    rating: float
    rating_count: int
    availability_status: str


class AdminOrderTiming(BaseModel):
    placed_at: str
    assigned_at: str | None = None
    packed_at: str | None = None
    ready_at: str | None = None
    picked_up_at: str | None = None
    delivered_at: str | None = None
    updated_at: str
    estimated_delivery_mins: int
    prep_duration_mins: int | None = None
    pickup_wait_mins: int | None = None
    delivery_duration_mins: int | None = None
    total_duration_mins: int | None = None
    elapsed_mins: int | None = None
    sla_met: bool | None = None


class AdminOrderItem(BaseModel):
    menu_item_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    is_veg: bool
    allergen_note: str = ""
    matched_allergens: list[str] = Field(default_factory=list)


class AdminOrderBill(BaseModel):
    item_total: int
    discount_amount: int
    coupon_code: str | None = None
    taxable_food_value: int
    cgst_amount: float
    sgst_amount: float
    tax_amount: int
    delivery_fee: int
    platform_fee: int
    tip_amount: int
    grand_total: int


class AdminOrderPayment(BaseModel):
    payment_method: str
    transaction_id: str
    payment_status: AdminOrderPaymentStatus
    payment_reference_note: str
    commission_rate_pct: int
    commission_amount: int
    owner_net_payable: int
    owner_settlement_status: str
    settlement_batch_id: str | None = None
    credited_at: str | None = None
    partner_payout_amount: int
    partner_tip_amount: int
    partner_total_payable: int


class AdminOrderReviewNote(BaseModel):
    review_id: str
    rating: int
    dish_highlight: str
    comment: str
    created_at: str


class AdminOrderComplaintNote(BaseModel):
    ticket_id: str
    subject: str
    issue_category: str
    status: str
    created_at: str


class AdminOrderDetail(BaseModel):
    order_id: str
    invoice_number: str
    invoice_status: AdminOrderInvoiceStatus
    invoice_generated_at: str | None = None
    business_date: str
    status: AdminOrderStatus
    dispatch_status: str
    waitlist_reason: str = ""
    stock_state: str = "NONE"
    cooking_instructions: str = ""
    opt_out_cutlery: bool = False
    pickup_qr_active: bool = False
    label_pasted: bool = False
    customer: AdminOrderCustomer
    restaurant: AdminOrderRestaurant
    handler: AdminOrderHandler | None = None
    delivery_partner: AdminOrderDeliveryPartner | None = None
    timing: AdminOrderTiming
    items: list[AdminOrderItem]
    bill: AdminOrderBill
    payment: AdminOrderPayment
    review: AdminOrderReviewNote | None = None
    complaints: list[AdminOrderComplaintNote] = Field(default_factory=list)


class CancelAdminOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=300)


class AdminTrackingPoint(BaseModel):
    lat: float
    lng: float


class AdminTrackingTimelineStep(BaseModel):
    status: str
    label: str
    description: str
    completed: bool
    current: bool


class AdminTrackedOrder(BaseModel):
    order_id: str
    invoice_number: str
    status: AdminOrderStatus
    dispatch_status: str
    waitlist_reason: str = ""
    customer_name: str
    customer_phone: str = ""
    drop_area: str = ""
    drop_address: str = ""
    restaurant_id: str
    restaurant_name: str
    restaurant_locality: str = ""
    handler_name: str | None = None
    handler_station: str | None = None
    delivery_partner_id: str | None = None
    delivery_partner_name: str | None = None
    delivery_partner_vehicle: str | None = None
    delivery_partner_phone: str | None = None
    delivery_partner_availability: str | None = None
    item_count: int
    grand_total: int
    payment_method: str
    placed_at: str
    packed_at: str | None = None
    ready_at: str | None = None
    picked_up_at: str | None = None
    delivered_at: str | None = None
    estimated_delivery_mins: int
    elapsed_mins: int | None = None
    eta_minutes: int
    sla_status: str
    progress_pct: int
    stage_label: str
    stage_description: str
    package_tracking_live: bool = False
    restaurant_lat: float
    restaurant_lng: float
    customer_lat: float
    customer_lng: float
    rider_lat: float
    rider_lng: float
    rider_location_updated_at: str | None = None
    route_polyline: list[AdminTrackingPoint] = Field(default_factory=list)
    timeline: list[AdminTrackingTimelineStep] = Field(default_factory=list)


class AdminOrderTrackingSummary(BaseModel):
    active_count: int
    kitchen_stage_count: int
    ready_for_pickup_count: int
    in_transit_count: int
    unassigned_count: int
    delayed_count: int
    on_track_count: int


class AdminOrderTrackingResponse(BaseModel):
    summary: AdminOrderTrackingSummary
    orders: list[AdminTrackedOrder]
