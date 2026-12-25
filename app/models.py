import datetime as dt
from sqlalchemy import (event, create_engine, Column, Integer, String, Float, Boolean, DateTime,
                        ForeignKey, Text, JSON, UniqueConstraint)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from sqlalchemy.types import TypeDecorator
from .config import env
from . import finite

Base = declarative_base()
def now(): return dt.datetime.now(dt.timezone.utc)

class Num(TypeDecorator):
    """A Float column that never stores NaN or Infinity, and reads an unusable stored value (left by an earlier version) as `fallback`."""
    impl = Float
    cache_ok = True
    def __init__(self, fallback=None):
        super().__init__(); self.fallback = fallback
    def process_bind_param(self, v, dialect):
        if isinstance(v, float) and v - v != 0: raise finite.NonFinite(str(v))
        return v
    def process_result_value(self, v, dialect):
        return v if v is not None and finite.ok(v) else self.fallback

class Org(Base):
    __tablename__ = "orgs"
    id = Column(Integer, primary_key=True); name = Column(String, unique=True); type = Column(String)
    profile = Column(JSON, nullable=True)                     # legal name, registration number, address, country/state/district/postcode, contacts, authorised administrator, billing and tax details
    verification_status = Column(String, nullable=False, default="unverified", server_default="unverified")   # unverified | pending | verified | rejected
    verified_by = Column(String, nullable=True); verified_at = Column(DateTime, nullable=True)

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True); email = Column(String, unique=True)
    password_hash = Column(String, nullable=True)
    role = Column(String)  # admin, owner, consultant, assessor, authority
    org_id = Column(Integer, ForeignKey("orgs.id"))
    is_active = Column(Boolean, default=True, nullable=False, server_default="1")
    mfa_enabled = Column(Boolean, default=False, nullable=False, server_default="0")
    mfa_secret_enc = Column(String, nullable=True)      # TOTP secret, Fernet-encrypted
    mfa_pending_enc = Column(String, nullable=True)     # secret awaiting first code during enrolment
    mfa_last_step = Column(Integer, default=0)          # last accepted TOTP step (replay protection)
    recovery_hashes = Column(JSON, nullable=True)       # SHA-256 of unused recovery codes
    password_changed_at = Column(DateTime, nullable=True)
    custom_role_id = Column(Integer, ForeignKey("custom_roles.id"), nullable=True)   # optional restriction profile on top of `role`
    sessions_valid_after = Column(Integer, default=0)   # tokens issued before this unix time are void
    email_notifications = Column(Boolean, default=True, nullable=False, server_default="1")   # master switch for notification e-mails
    email_muted = Column(JSON, nullable=True)           # notification kinds this user does not want by e-mail

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id = Column(Integer, primary_key=True); jti = Column(String, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    created = Column(DateTime, default=now); expires = Column(DateTime); last_seen = Column(DateTime, default=now)
    revoked = Column(Boolean, default=False, nullable=False, server_default="0")
    ip = Column(String); user_agent = Column(String)
    __mapper_args__ = {"eager_defaults": False}

class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id = Column(Integer, primary_key=True); email = Column(String, index=True); ip = Column(String, index=True)
    at = Column(DateTime, default=now, index=True); ok = Column(Boolean, default=False)
    __mapper_args__ = {"eager_defaults": False}

class Building(Base):
    __tablename__ = "buildings"
    id = Column(Integer, primary_key=True); code = Column(String, unique=True)
    name = Column(String); category = Column(String); lat = Column(Num()); lon = Column(Num())
    built_up_area = Column(Num()); floors = Column(Integer); stage = Column(String, default="design")
    org_id = Column(Integer, ForeignKey("orgs.id")); created = Column(DateTime, default=now)
    # --- extended profile (all optional so older records stay valid) ---
    ownership_type = Column(String, nullable=True); developer_name = Column(String, nullable=True); use_type = Column(String, nullable=True)
    address = Column(String, nullable=True); city = Column(String, nullable=True); district = Column(String, nullable=True)
    state = Column(String, nullable=True); pin_code = Column(String, nullable=True); country = Column(String, default="IN")
    climate_zone = Column(String, nullable=True); elevation_m = Column(Num(), nullable=True)
    plot_area = Column(Num(), nullable=True); carpet_area = Column(Num(), nullable=True); basement_area = Column(Num(), nullable=True)
    basement_levels = Column(Integer, nullable=True); height_m = Column(Num(), nullable=True)
    construction_year = Column(Integer, nullable=True); occupancy_capacity = Column(Integer, nullable=True)
    systems = Column(JSON, nullable=True)  # hvac, lighting, water_supply, stp, rainwater_harvesting, solar_kwp, lifts, bms ...
    campus_id = Column(Integer, ForeignKey("campuses.id"), nullable=True)

class Campus(Base):
    __tablename__ = "campuses"
    id = Column(Integer, primary_key=True); org_id = Column(Integer, ForeignKey("orgs.id")); name = Column(String)

class BuildingFloor(Base):
    __tablename__ = "building_floors"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    label = Column(String); level = Column(Integer); area = Column(Num(0.0)); use = Column(String, nullable=True)

class BuildingChange(Base):  # append-only field-level history
    __tablename__ = "building_changes"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    field = Column(String); old = Column(Text); new = Column(Text); by = Column(String); at = Column(DateTime, default=now)

class BuildingOwnership(Base):  # append-only: who held the building and when
    __tablename__ = "building_ownership"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    from_org_id = Column(Integer, nullable=True); to_org_id = Column(Integer); reason = Column(Text); by = Column(String); at = Column(DateTime, default=now)

class Framework(Base):
    __tablename__ = "frameworks"
    id = Column(Integer, primary_key=True); code = Column(String); name = Column(String)

class FrameworkVersion(Base):
    __tablename__ = "framework_versions"
    id = Column(Integer, primary_key=True); framework_id = Column(Integer, ForeignKey("frameworks.id"))
    version = Column(String); building_types = Column(JSON); levels = Column(JSON); validity_years = Column(Integer, nullable=True)
    requires_technical_review = Column(Boolean, default=False)
    published = Column(Boolean, default=False)
    effective_from = Column(String, nullable=True); effective_until = Column(String, nullable=True)   # ISO dates; empty = no limit
    parent_version_id = Column(Integer, ForeignKey("framework_versions.id"), nullable=True)           # set when created by publishing an addendum
    lifecycle = Column(String, nullable=False, default="validated", server_default="validated")        # imported | under_validation | validated | suspended | superseded
    provenance = Column(JSON, nullable=True)     # publisher, document, edition, URL, dates, extraction method, authorisation status
    validation = Column(JSON, nullable=True)     # source-reported vs calculated totals, discrepancy, unresolved issues, checks, reviewer
    rules = Column(JSON, nullable=True)          # declarative scoring rules: category_caps
    credits = relationship("Credit", cascade="all", order_by="Credit.id")

class Credit(Base):
    __tablename__ = "credits"
    id = Column(Integer, primary_key=True); version_id = Column(Integer, ForeignKey("framework_versions.id"))
    code = Column(String); category = Column(String); name = Column(String)
    mandatory = Column(Boolean); max_points = Column(Num(0.0))
    condition = Column(JSON, nullable=True)   # when the credit applies: {categories, min_area, max_area, min_floors, max_floors, stages}
    paths = Column(JSON, nullable=True)       # alternative compliance paths: [{code, name, max_points}]
    meta = Column(JSON, nullable=True)        # objective, evidence_requirements, accepted_evidence, references, effective_date, depends_on (descriptive; never evaluated)

class Application(Base):
    __tablename__ = "applications"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    version_id = Column(Integer, ForeignKey("framework_versions.id"))
    applicant_id = Column(Integer, ForeignKey("users.id")); assessor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String, default="Draft"); created = Column(DateTime, default=now)
    previous_cert_number = Column(String, nullable=True)  # set for recertification applications
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # technical reviewer
    assessments = relationship("Assessment", cascade="all", order_by="Assessment.id")

class Assessment(Base):  # per-credit claim + assessor decision
    __tablename__ = "assessments"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"))
    credit_id = Column(Integer, ForeignKey("credits.id")); claimed_points = Column(Num(0.0), default=0)
    awarded_points = Column(Num(), nullable=True); decision = Column(String, default="Pending")
    comment = Column(Text); path = Column(String, nullable=True)

class Evidence(Base):
    __tablename__ = "evidence"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"))
    title = Column(String); basis = Column(String, default="design_estimate")
    status = Column(String, default="Uploaded")
    versions = relationship("EvidenceVersion", cascade="all", order_by="EvidenceVersion.id")
    folder = Column(String, default="Other")
    expires_on = Column(String, nullable=True)  # ISO date; evidence past this date counts as Expired
    credit_ids = Column(JSON, default=list)
    carried_from_id = Column(Integer, nullable=True)  # evidence id in the previous application

class EvidenceVersion(Base):
    __tablename__ = "evidence_versions"
    id = Column(Integer, primary_key=True); evidence_id = Column(Integer, ForeignKey("evidence.id"))
    sha256 = Column(String); filename = Column(String); reason = Column(String)
    mime = Column(String, nullable=True); size = Column(Integer, nullable=True)
    uploaded_by = Column(Integer); created = Column(DateTime, default=now)

class Extraction(Base):
    """One stored reading of an evidence file: engine, status, text, candidates and the suggestions a person accepted or rejected."""
    __tablename__ = "extractions"
    id = Column(Integer, primary_key=True); evidence_id = Column(Integer, ForeignKey("evidence.id"), index=True)
    version_id = Column(Integer, nullable=True); sha256 = Column(String); engine = Column(String); status = Column(String)  # extracted | needs_ocr | failed
    words = Column(Integer, nullable=True); text = Column(Text, nullable=True); figures = Column(JSON, nullable=True); expiry_candidates = Column(JSON, nullable=True)
    suggestions = Column(JSON, nullable=True); error = Column(Text, nullable=True); created_by = Column(String, nullable=True); created = Column(DateTime, default=now)

class Baseline(Base):
    """A building's reference level for energy or water, kept as history (the latest row is current)."""
    __tablename__ = "baselines"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    kind = Column(String); value = Column(Num()); unit = Column(String); period = Column(String, nullable=True)   # period e.g. "2023" or "2023-04..2024-03"
    basis = Column(String, default="measured"); note = Column(Text, nullable=True); set_by = Column(String); created = Column(DateTime, default=now)

class GeoLayer(Base):
    """A hazard layer (polygons with a level) from a named source. Only approved layers feed hazard screening."""
    __tablename__ = "geo_layers"
    id = Column(Integer, primary_key=True); name = Column(String); hazard = Column(String, index=True); provider = Column(String); source_url = Column(String, nullable=True)
    licence = Column(String, nullable=True); terms_verified = Column(Boolean, default=False, nullable=False, server_default="0"); version = Column(String, nullable=True)
    data_year = Column(Integer, nullable=True); resolution = Column(String, nullable=True); status = Column(String, default="draft")   # draft | approved | retired
    features = Column(JSON); feature_count = Column(Integer, default=0); holes_ignored = Column(Integer, default=0); sha256 = Column(String)
    uploaded_by = Column(String); approved_by = Column(String, nullable=True); created = Column(DateTime, default=now); history = Column(JSON, nullable=True)

class ClimateData(Base):
    """One fetch of climate data for a building from a named provider, with what was sent, a hash of what came back and the derived summary."""
    __tablename__ = "climate_data"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True); provider = Column(String)
    year_from = Column(Integer); year_to = Column(Integer); lat_sent = Column(Num()); lon_sent = Column(Num()); source_url = Column(String); licence = Column(String)
    status = Column(String); error = Column(Text, nullable=True); monthly = Column(JSON, nullable=True); summary = Column(JSON, nullable=True); response_sha256 = Column(String, nullable=True)
    fetched_by = Column(String); created = Column(DateTime, default=now)

class LandCover(Base):
    """One land-cover lookup for a building: the area that was sent, what came back and the derived shares. No access token is kept."""
    __tablename__ = "land_cover"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True); theme = Column(String)
    radius_m = Column(Integer); geometry_sent = Column(Text); year = Column(String); source_url = Column(String); status = Column(String); error = Column(Text, nullable=True)
    rows = Column(JSON, nullable=True); summary = Column(JSON, nullable=True); response_sha256 = Column(String, nullable=True); fetched_by = Column(String); created = Column(DateTime, default=now)

class Observation(Base):
    __tablename__ = "observations"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"))
    credit_id = Column(Integer, nullable=True); issue = Column(Text); response = Column(Text)
    status = Column(String, default="Open")  # Open, Responded, Closed, Reopened
    due = Column(String, nullable=True); opened_by = Column(String, nullable=True)

class ObservationMessage(Base):  # append-only thread
    __tablename__ = "observation_messages"
    id = Column(Integer, primary_key=True); observation_id = Column(Integer, ForeignKey("observations.id"), index=True)
    author = Column(String); author_role = Column(String); body = Column(Text); kind = Column(String, default="message"); at = Column(DateTime, default=now)

class ScoreVersion(Base):  # append-only
    __tablename__ = "score_versions"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"))
    result = Column(JSON); indicative = Column(Boolean); created = Column(DateTime, default=now)

class Certificate(Base):
    __tablename__ = "certificates"
    id = Column(Integer, primary_key=True); number = Column(String, unique=True)
    application_id = Column(Integer, ForeignKey("applications.id")); rating = Column(String)
    status = Column(String, default="Active"); reason = Column(String); issued = Column(DateTime, default=now)
    valid_until = Column(String, nullable=True)  # ISO date or None (no expiry)
    def status_on(self, day=None):
        """The status as of a day: an active certificate past its validity date is expired (the stored status does not change)."""
        day = (day or dt.date.today()).isoformat()
        return "Expired" if self.status == "Active" and self.valid_until and day > self.valid_until else self.status

class Audit(Base):  # append-only
    __tablename__ = "audit"
    __table_args__ = {"implicit_returning": False}   # RLS lets everyone append but only oversight roles read: no INSERT ... RETURNING
    id = Column(Integer, primary_key=True); at = Column(DateTime, default=now)
    actor = Column(String); action = Column(String); entity = Column(String); detail = Column(JSON)

class EmissionFactor(Base):
    __tablename__ = "emission_factors"
    id = Column(Integer, primary_key=True); activity = Column(String); unit = Column(String)  # e.g. grid_electricity, kWh
    kg_co2e_per_unit = Column(Num()); source = Column(String); version = Column(String)
    year = Column(Integer); region = Column(String); gwp_basis = Column(String, default="AR5")
    status = Column(String, default="draft", server_default="legacy")  # legacy (pre-governance, unverified) | draft | approved | retired; only approved, in-validity factors may be used in NEW calculations
    source_url = Column(String, nullable=True); valid_from = Column(String, nullable=True); valid_to = Column(String, nullable=True)
    scope = Column(Integer, nullable=True); approved_by = Column(String, nullable=True); approved_at = Column(DateTime, nullable=True)
    supersedes_id = Column(Integer, nullable=True); notes = Column(Text, nullable=True)
    history = Column(JSON, nullable=True); created_by = Column(String, nullable=True)  # history: append-only list of status changes

class CalcResult(Base):  # append-only
    __tablename__ = "calc_results"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    indicator = Column(String); value = Column(Num()); unit = Column(String)
    basis = Column(String)  # design_estimate | measured | calculated
    inputs = Column(JSON); method = Column(String); period = Column(String); created = Column(DateTime, default=now)

class Meter(Base):
    __tablename__ = "meters"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    name = Column(String); kind = Column(String); unit = Column(String); serial = Column(String, nullable=True)
    source = Column(String, default="manual")  # manual | csv | bms | utility_bill
    active = Column(Boolean, default=True, nullable=False, server_default="1"); created = Column(DateTime, default=now)
    interval_minutes = Column(Integer, nullable=True)   # length of one interval sample; inferred from sample spacing when empty

class MeterReading(Base):
    __tablename__ = "meter_readings"
    id = Column(Integer, primary_key=True); meter_id = Column(Integer, ForeignKey("meters.id"), index=True)
    period_start = Column(String); period_end = Column(String)   # ISO dates, both inclusive
    value = Column(Num(0.0)); quality = Column(String, default="actual")  # actual | estimated
    note = Column(String, nullable=True); entered_by = Column(String); created = Column(DateTime, default=now)
    origin = Column(String, default="manual", server_default="manual")   # manual | feed (rolled up from BMS/IoT samples)

class UtilityBill(Base):
    __tablename__ = "utility_bills"
    id = Column(Integer, primary_key=True); meter_id = Column(Integer, ForeignKey("meters.id"), index=True)
    bill_number = Column(String); period_start = Column(String); period_end = Column(String)
    units = Column(Num(0.0)); amount = Column(Num(0.0)); currency = Column(String, default="INR")
    filename = Column(String); mime = Column(String); sha256 = Column(String); reading_id = Column(Integer, nullable=True)
    uploaded_by = Column(String); created = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("meter_id", "bill_number", name="uq_utility_bills_meter_number"),)

class Tariff(Base):
    __tablename__ = "tariffs"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    kind = Column(String); name = Column(String); effective_from = Column(String); effective_to = Column(String, nullable=True)
    slabs = Column(JSON)            # [{"up_to": 100, "rate": 5.0}, ..., {"up_to": null, "rate": 8.0}]; one slab = flat rate
    fixed_monthly = Column(Num(0.0), default=0); currency = Column(String, default="INR")
    tou_periods = Column(JSON, nullable=True)           # [{"name","start_hour","end_hour","days":"all|weekdays|weekends","rate"}]; uncovered hours use the single open slab
    demand_rate = Column(Num(), nullable=True)          # currency per kW of the month's peak demand
    demand_interval_minutes = Column(Integer, nullable=True)
    utc_offset_minutes = Column(Integer, default=0, server_default="0")   # local time for time-of-use hours and demand blocks
    active = Column(Boolean, default=True, nullable=False, server_default="1"); created = Column(DateTime, default=now)

class Sensor(Base):   # indoor environmental quality sensor
    __tablename__ = "sensors"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    name = Column(String); kind = Column(String); zone = Column(String, nullable=True); floor = Column(Integer, nullable=True)
    active = Column(Boolean, default=True, nullable=False, server_default="1"); created = Column(DateTime, default=now)

class SensorSample(Base):
    __tablename__ = "sensor_samples"
    id = Column(Integer, primary_key=True); sensor_id = Column(Integer, ForeignKey("sensors.id"), index=True)
    ts = Column(String); value = Column(Num(0.0))   # ts: UTC "YYYY-MM-DDTHH:MM:SS"
    __table_args__ = (UniqueConstraint("sensor_id", "ts", name="uq_sensor_samples_sensor_ts"),)

class IeqLimit(Base):   # per-building override of the default comfort/health band for a sensor kind
    __tablename__ = "ieq_limits"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    kind = Column(String); min_value = Column(Num(), nullable=True); max_value = Column(Num(), nullable=True); basis = Column(String, nullable=True)
    __table_args__ = (UniqueConstraint("building_id", "kind", name="uq_ieq_limits_building_kind"),)

class IngestKey(Base):
    __tablename__ = "ingest_keys"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    name = Column(String); prefix = Column(String); key_hash = Column(String, unique=True)
    created = Column(DateTime, default=now); created_by = Column(String); revoked = Column(Boolean, default=False, nullable=False, server_default="0")
    last_used = Column(DateTime, nullable=True)

class MeterSample(Base):   # raw interval samples from a BMS / IoT gateway; value = consumption in the interval ending at ts
    __tablename__ = "meter_samples"
    id = Column(Integer, primary_key=True); meter_id = Column(Integer, ForeignKey("meters.id"), index=True)
    ts = Column(String); value = Column(Num(0.0))   # ts: UTC "YYYY-MM-DDTHH:MM:SS"
    __table_args__ = (UniqueConstraint("meter_id", "ts", name="uq_meter_samples_meter_ts"),)

class AlertRule(Base):
    __tablename__ = "alert_rules"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    meter_id = Column(Integer, ForeignKey("meters.id"), nullable=True)   # null = every active meter of the building
    kind = Column(String)       # no_data (threshold = hours) | daily_max (threshold = units/day) | daily_spike (threshold = multiple of 14-day median)
    threshold = Column(Num(0.0)); active = Column(Boolean, default=True, nullable=False, server_default="1"); created = Column(DateTime, default=now)

class OpsReport(Base):   # immutable monthly snapshot
    __tablename__ = "ops_reports"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    month = Column(String); data = Column(JSON); created = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("building_id", "month", name="uq_ops_reports_building_month"),)

class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True); rule_id = Column(Integer, ForeignKey("alert_rules.id")); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    meter_id = Column(Integer, ForeignKey("meters.id")); message = Column(String); raised = Column(DateTime, default=now)
    status = Column(String, default="open")   # open | resolved
    dedupe = Column(String, unique=True)

class Inspection(Base):
    __tablename__ = "inspections"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    inspector = Column(String); notes = Column(Text); lat = Column(Num()); lon = Column(Num())
    photo_sha256 = Column(String, nullable=True); created = Column(DateTime, default=now)
    kind = Column(String, nullable=True); checklist = Column(JSON, nullable=True)

class NonConformance(Base):
    __tablename__ = "non_conformances"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    inspection_id = Column(Integer, ForeignKey("inspections.id")); credit_code = Column(String)
    description = Column(Text); responsible = Column(String); corrective_action = Column(Text)
    due = Column(String); status = Column(String, default="Open")  # Open, Action taken, Verified closed
    closure_evidence_sha256 = Column(String, nullable=True)

class SiteBoundary(Base):  # append-only versions
    __tablename__ = "site_boundaries"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    ring = Column(JSON); area_m2 = Column(Num(0.0)); created = Column(DateTime, default=now); by = Column(String)

class ClimateIndicator(Base):
    __tablename__ = "climate_indicators"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    hazard = Column(String)  # flood, heat, cyclone, coastal, landslide, water_stress, air_quality, biodiversity
    level = Column(String)  # low, moderate, high, very_high
    evidence_type = Column(String)  # observed, historical, modelled, projected, professional
    source = Column(String); source_date = Column(String); resolution = Column(String); notes = Column(Text)
    by = Column(String); created = Column(DateTime, default=now)

class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"))
    entity = Column(String)  # inspection:3, nc:2
    sha256 = Column(String); mime = Column(String); size = Column(Integer); original_name = Column(String)
    by = Column(String); created = Column(DateTime, default=now)

class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = {"implicit_returning": False}   # rows are created for other users, so the creator cannot read them back
    id = Column(Integer, primary_key=True); user_id = Column(Integer, ForeignKey("users.id"))
    kind = Column(String); message = Column(Text); ref = Column(String); dedupe = Column(String, unique=True)
    read = Column(Boolean, default=False); created = Column(DateTime, default=now)

class CertStatusHistory(Base):  # append-only record of every certificate status change (CRT-004)
    __tablename__ = "cert_status_history"
    id = Column(Integer, primary_key=True); certificate_number = Column(String, index=True)
    from_status = Column(String); to_status = Column(String); reason = Column(Text); by = Column(String); at = Column(DateTime, default=now)

class ProjectMember(Base):   # cross-organisation access to one building (project team)
    __tablename__ = "project_members"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True); access = Column(String, default="view")   # view | contribute | manage
    added_by = Column(String); added_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("building_id", "user_id", name="uq_project_members_building_user"),)

class Appeal(Base):
    __tablename__ = "appeals"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"), index=True)
    filed_by = Column(String); reason = Column(Text); filed_at = Column(DateTime, default=now)
    status = Column(String, default="Open")   # Open | Upheld (rejection stands) | Reassessment granted
    original_assessor_id = Column(Integer, nullable=True)   # may not reassess
    decided_by = Column(String, nullable=True); decision_note = Column(Text, nullable=True); decided_at = Column(DateTime, nullable=True)

class CoiDeclaration(Base):   # an assessor's conflict-of-interest declaration for one application
    __tablename__ = "coi_declarations"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id")); conflict = Column(Boolean, default=False); note = Column(Text, nullable=True); at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("application_id", "user_id", name="uq_coi_application_user"),)

class AppStatusHistory(Base):
    __tablename__ = "app_status_history"
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"), index=True)
    from_status = Column(String); to_status = Column(String); reason = Column(Text); by = Column(String); at = Column(DateTime, default=now)

def normalise_url(url):
    """Accept postgres:// and postgresql:// (common in hosting env vars) and force the psycopg3 driver."""
    if url.startswith("postgres://"): url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"): url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url

def database_url():
    import os
    return normalise_url(env("DATABASE_URL", "sqlite:///./app.db"))

def _apply_ctx(session, connection):
    if connection.dialect.name != "postgresql": return
    from sqlalchemy import text
    c = session.info.get("ctx") or {}
    connection.execute(text("select set_config('app.role', :r, true), set_config('app.org_id', :o, true), set_config('app.uid', :u, true)"),
                       {"r": c.get("role") or "", "o": str(c.get("org_id") or ""), "u": str(c.get("uid") or "")})

class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    __table_args__ = {"implicit_returning": False}
    id = Column(Integer, primary_key=True); user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    to_email = Column(String); subject = Column(String); body = Column(Text); kind = Column(String)
    status = Column(String, default="queued", index=True)      # queued | sent | failed
    attempts = Column(Integer, default=0); last_error = Column(Text); next_attempt = Column(DateTime, default=now)
    created = Column(DateTime, default=now); sent_at = Column(DateTime, nullable=True)
    dedupe = Column(String, unique=True, nullable=True)

class AuthToken(Base):
    """One-time invite / password-reset links. Only the SHA-256 of the token is stored."""
    __tablename__ = "auth_tokens"
    id = Column(Integer, primary_key=True); user_id = Column(Integer, ForeignKey("users.id"), index=True)
    kind = Column(String)                                     # invite | reset
    token_hash = Column(String, unique=True); expires = Column(DateTime); used_at = Column(DateTime, nullable=True)
    created = Column(DateTime, default=now)

class JobRun(Base):
    """Scheduler state, shared by every worker process: whoever claims a due job first runs it."""
    __tablename__ = "job_runs"
    id = Column(Integer, primary_key=True); name = Column(String, unique=True)
    next_due = Column(DateTime); locked_until = Column(DateTime, nullable=True)
    last_started = Column(DateTime, nullable=True); last_finished = Column(DateTime, nullable=True)
    last_status = Column(String, nullable=True); last_detail = Column(Text, nullable=True)

class WaterEntry(Base):
    """One monthly volume (kilolitres) per flow kind: sources, uses and the wastewater chain."""
    __tablename__ = "water_entries"
    __table_args__ = (UniqueConstraint("building_id", "month", "kind", name="uq_water_entries_building_month_kind"),)
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    month = Column(String); kind = Column(String); kl = Column(Num(0.0)); note = Column(String, nullable=True)
    entered_by = Column(String); updated = Column(DateTime, default=now)

class WasteEntry(Base):
    """Waste register line: one consignment, with where it went and who took it. Voided, never deleted."""
    __tablename__ = "waste_entries"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    date = Column(String, index=True); phase = Column(String); stream = Column(String); destination = Column(String); kg = Column(Num(0.0))
    hauler = Column(String, nullable=True); facility = Column(String, nullable=True); ticket_ref = Column(String, nullable=True); note = Column(String, nullable=True)
    voided = Column(Boolean, default=False, nullable=False, server_default="0"); void_reason = Column(String, nullable=True); voided_by = Column(String, nullable=True)
    entered_by = Column(String); created = Column(DateTime, default=now)

class Material(Base):
    """Material / EPD catalogue. org_id NULL = platform-wide (admin-maintained); otherwise visible to that organisation only."""
    __tablename__ = "materials"
    id = Column(Integer, primary_key=True); org_id = Column(Integer, ForeignKey("orgs.id"), nullable=True, index=True)
    name = Column(String); category = Column(String); unit = Column(String)
    gwp_a1_a3 = Column(Num(0.0)); gwp_a4 = Column(Num(), nullable=True); gwp_a5 = Column(Num(), nullable=True); gwp_c1_c4 = Column(Num(), nullable=True)   # kgCO2e per unit
    supplier = Column(String, nullable=True); source = Column(String, default="generic")      # generic | epd | manufacturer_declaration
    epd_number = Column(String, nullable=True); epd_programme = Column(String, nullable=True); epd_valid_until = Column(String, nullable=True)
    epd_verified = Column(Boolean, default=False, nullable=False, server_default="0")
    recycled_content_pct = Column(Num(), nullable=True); density_kg_m3 = Column(Num(), nullable=True); region = Column(String, nullable=True)
    status = Column(String, default="active"); created_by = Column(String); created = Column(DateTime, default=now)

class BuildingMaterial(Base):
    """Bill of quantities line: how much of a catalogue material a building uses."""
    __tablename__ = "building_materials"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    material_id = Column(Integer, ForeignKey("materials.id")); quantity = Column(Num(0.0))
    element = Column(String, nullable=True); supplier = Column(String, nullable=True); invoice_ref = Column(String, nullable=True)
    recycled_content_pct = Column(Num(), nullable=True)       # declared for this delivery; overrides the catalogue value
    note = Column(String, nullable=True); entered_by = Column(String); created = Column(DateTime, default=now)

class NetZeroEval(Base):  # append-only snapshots
    __tablename__ = "net_zero_evals"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    overall = Column(String); result = Column(JSON); by = Column(String); created = Column(DateTime, default=now)

class FrameworkAddendum(Base):
    """A change set against a published framework version. Publishing it creates a new version; the base version is never edited."""
    __tablename__ = "framework_addenda"
    __table_args__ = (UniqueConstraint("base_version_id", "number", name="uq_framework_addenda_base_number"),)
    id = Column(Integer, primary_key=True); base_version_id = Column(Integer, ForeignKey("framework_versions.id"), index=True); number = Column(Integer)
    title = Column(String); rationale = Column(Text); effective_from = Column(String); changes = Column(JSON)
    status = Column(String, default="draft")      # draft | published
    result_version_id = Column(Integer, ForeignKey("framework_versions.id"), nullable=True)
    created_by = Column(String); created = Column(DateTime, default=now); published_by = Column(String, nullable=True); published_at = Column(DateTime, nullable=True)

class SsoProvider(Base):
    """An OpenID Connect identity provider. Users who sign in through it are matched by verified e-mail, or created on first sign-in when enabled."""
    __tablename__ = "sso_providers"
    id = Column(Integer, primary_key=True); name = Column(String, unique=True); issuer = Column(String); client_id = Column(String); client_secret_enc = Column(String)
    scopes = Column(String, default="openid email profile"); allowed_domains = Column(JSON, default=list)       # e-mail domains that may use it; must not be empty
    org_id = Column(Integer, ForeignKey("orgs.id"), nullable=True)           # organisation new users are created in (when auto-create is on)
    auto_create = Column(Boolean, default=False, nullable=False, server_default="0"); default_role = Column(String, default="owner")
    allow_privileged = Column(Boolean, default=False, nullable=False, server_default="0")   # may sign in admin / authority / assessor / reviewer accounts
    trust_idp_mfa = Column(Boolean, default=False, nullable=False, server_default="0")      # skip the platform's own second factor
    enabled = Column(Boolean, default=True, nullable=False, server_default="1"); created = Column(DateTime, default=now)

class SsoState(Base):
    """One pending sign-in (state, nonce, PKCE verifier). Single use, 10 minutes."""
    __tablename__ = "sso_states"
    id = Column(Integer, primary_key=True); provider_id = Column(Integer, ForeignKey("sso_providers.id")); state_hash = Column(String, unique=True)
    nonce = Column(String); verifier = Column(String); expires = Column(DateTime); created = Column(DateTime, default=now)

class SsoIdentity(Base):
    """Links a provider's stable subject id to a user, so a changed e-mail address at the provider cannot take over another account."""
    __tablename__ = "sso_identities"
    __table_args__ = (UniqueConstraint("provider_id", "subject", name="uq_sso_identities_provider_subject"),)
    id = Column(Integer, primary_key=True); provider_id = Column(Integer, ForeignKey("sso_providers.id")); subject = Column(String)
    user_id = Column(Integer, ForeignKey("users.id"), index=True); linked = Column(DateTime, default=now); last_login = Column(DateTime, nullable=True)

def set_ctx(session, role, org_id=None, uid=None):
    """Tell PostgreSQL row-level security who is asking. Applies to the open transaction and to every later one on this session."""
    session.info["ctx"] = {"role": role, "org_id": org_id, "uid": uid}
    if session.in_transaction(): _apply_ctx(session, session.connection())

def make_session(url=None):
    import os
    url = normalise_url(url) if url else database_url()
    kw = {"json_serializer": finite.dumps}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False}
        if url.endswith(":memory:"):
            from sqlalchemy.pool import StaticPool; kw["poolclass"] = StaticPool
    else:
        kw["pool_pre_ping"] = True
    eng = create_engine(url, **kw)
    # SQLite (dev/tests) is created directly; other databases use Alembic migrations unless explicitly overridden.
    if url.startswith("sqlite") or os.environ.get("AUTO_CREATE_SCHEMA") == "1": Base.metadata.create_all(eng)
    factory = sessionmaker(eng, expire_on_commit=False)
    event.listen(factory, "after_begin", lambda session, tx, conn: _apply_ctx(session, conn))   # every new transaction gets the caller's context
    return factory

class RetentionPolicy(Base):   # admin-set retention period per class of operational data (see app/retention.py)
    __tablename__ = "retention_policies"
    id = Column(Integer, primary_key=True); key = Column(String, unique=True); days = Column(Integer); enabled = Column(Boolean, default=False, nullable=False, server_default="0")
    updated = Column(DateTime, default=now); updated_by = Column(String)

class LegalHold(Base):   # suspends purging and erasure for one organisation
    __tablename__ = "legal_holds"
    id = Column(Integer, primary_key=True); org_id = Column(Integer, ForeignKey("orgs.id"), index=True); reason = Column(String)
    placed_by = Column(String); created = Column(DateTime, default=now); released_at = Column(DateTime, nullable=True); released_by = Column(String, nullable=True)

class FileScan(Base):   # one row per stored file (content hash): the latest malware-scan verdict
    __tablename__ = "file_scans"
    id = Column(Integer, primary_key=True); sha256 = Column(String, unique=True, index=True); size = Column(Integer, nullable=True)
    status = Column(String, index=True)     # clean | suspicious | infected | unscanned
    detail = Column(String, nullable=True); engine = Column(String, nullable=True)
    first_seen = Column(DateTime, default=now); scanned_at = Column(DateTime, default=now)
    purged = Column(Boolean, default=False, nullable=False, server_default="0")


class Milestone(Base):
    __tablename__ = "milestones"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    name = Column(String); phase = Column(String); planned_date = Column(String); actual_date = Column(String, nullable=True)
    percent = Column(Num(0.0), default=0); note = Column(String, nullable=True); created_by = Column(String); updated = Column(DateTime, default=now)

class ChecklistItem(Base):
    """Stored state of a stage checklist line (template lines appear once toggled; custom lines are always stored)."""
    __tablename__ = "checklist_items"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    stage = Column(String); code = Column(String); text = Column(String, nullable=True); required = Column(Boolean, default=False, nullable=False, server_default="0")
    custom = Column(Boolean, default=False, nullable=False, server_default="0"); done = Column(Boolean, default=False, nullable=False, server_default="0")
    done_by = Column(String, nullable=True); done_at = Column(DateTime, nullable=True); note = Column(String, nullable=True)

class InspectionSchedule(Base):
    __tablename__ = "inspection_schedule"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    title = Column(String); due = Column(String); assignee = Column(String, nullable=True); status = Column(String, default="scheduled")  # scheduled, done, cancelled
    inspection_id = Column(Integer, ForeignKey("inspections.id"), nullable=True); created_by = Column(String); created = Column(DateTime, default=now)


class Survey(Base):
    __tablename__ = "surveys"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    title = Column(String); token = Column(String, unique=True, index=True); status = Column(String, default="open")   # open | closed
    zones = Column(JSON, nullable=True); min_responses = Column(Integer, default=10); created_by = Column(String); created = Column(DateTime, default=now)

class SurveyResponse(Base):
    __tablename__ = "survey_responses"
    id = Column(Integer, primary_key=True); survey_id = Column(Integer, ForeignKey("surveys.id"), index=True)
    zone = Column(String, nullable=True); scores = Column(JSON); comment = Column(String, nullable=True)
    client = Column(String, nullable=True, index=True)   # hash of the client address, only used to limit repeat submissions
    created = Column(DateTime, default=now)


class Measure(Base):
    """Catalogue of improvement measures (admin-managed; every entry names its source). Drives recommendations."""
    __tablename__ = "measures"
    id = Column(Integer, primary_key=True); name = Column(String); indicator = Column(String); saving_pct = Column(Num(0.0)); capex_per_m2 = Column(Num(), nullable=True)
    applies_categories = Column(JSON, nullable=True); source = Column(String); active = Column(Boolean, default=True, nullable=False, server_default="1"); created_by = Column(String); created = Column(DateTime, default=now)


class FeeSchedule(Base):
    __tablename__ = "fee_schedules"
    id = Column(Integer, primary_key=True); name = Column(String); framework_id = Column(Integer, ForeignKey("frameworks.id"), nullable=True); building_category = Column(String, nullable=True)
    currency = Column(String, default="INR"); base_amount = Column(Num(0.0), default=0); per_m2 = Column(Num(0.0), default=0); tax_pct = Column(Num(0.0), default=0)
    active = Column(Boolean, default=True, nullable=False, server_default="1"); created_by = Column(String); created = Column(DateTime, default=now)

class Invoice(Base):
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True); number = Column(String, unique=True); application_id = Column(Integer, ForeignKey("applications.id"), index=True)
    schedule_id = Column(Integer, ForeignKey("fee_schedules.id"), nullable=True); lines = Column(JSON); subtotal = Column(Num(0.0)); tax = Column(Num(0.0)); total = Column(Num(0.0)); currency = Column(String)
    status = Column(String, default="issued")   # issued | paid | void
    issued = Column(DateTime, default=now); paid_at = Column(DateTime, nullable=True); payment_ref = Column(String, nullable=True); recorded_by = Column(String, nullable=True); void_reason = Column(String, nullable=True)


class AdaptationAction(Base):
    __tablename__ = "adaptation_actions"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True)
    hazard = Column(String); action = Column(String); owner = Column(String, nullable=True); due = Column(String, nullable=True); cost = Column(Num(), nullable=True)
    status = Column(String, default="planned"); note = Column(String, nullable=True); created_by = Column(String); created = Column(DateTime, default=now)
    reduction_steps = Column(Integer, nullable=True)


class RiskInput(Base):
    """Human consequence rating (1-4) with rationale for one hazard of one building."""
    __tablename__ = "risk_inputs"
    __table_args__ = (UniqueConstraint("building_id", "hazard", name="uq_risk_inputs_building_hazard"),)
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True); hazard = Column(String)
    consequence = Column(Integer); rationale = Column(String); set_by = Column(String); updated = Column(DateTime, default=now)


class BmsPoint(Base):
    """A field-bus point (BACnet object, Modbus register, MQTT topic) mapped to a meter or sensor."""
    __tablename__ = "bms_points"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True); name = Column(String)
    protocol = Column(String); device_id = Column(Integer, nullable=True); object_type = Column(String, nullable=True); object_instance = Column(Integer, nullable=True)
    address = Column(String, nullable=True); target_kind = Column(String); target_id = Column(Integer); source_unit = Column(String); poll_seconds = Column(Integer, default=300)
    min_valid = Column(Num(), nullable=True); max_valid = Column(Num(), nullable=True); active = Column(Boolean, default=True, nullable=False, server_default="1")
    created_by = Column(String); created = Column(DateTime, default=now)


class AiUsage(Base):
    """One call to a model provider: who, which provider and model, size and outcome. No prompt or answer text is stored."""
    __tablename__ = "ai_usage"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), nullable=True, index=True); user_email = Column(String); purpose = Column(String)
    provider = Column(String); model = Column(String); input_tokens = Column(Integer, nullable=True); output_tokens = Column(Integer, nullable=True); latency_ms = Column(Integer, nullable=True)
    status = Column(String); guard_flagged = Column(Boolean, default=False, nullable=False, server_default="0"); created = Column(DateTime, default=now)


class CarbonTarget(Base):
    __tablename__ = "carbon_targets"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), unique=True)
    baseline_year = Column(Integer); baseline_tco2e = Column(Num(), nullable=True); target_year = Column(Integer); target_pct_reduction = Column(Num(), nullable=True); target_tco2e = Column(Num(), nullable=True)
    set_by = Column(String); updated = Column(DateTime, default=now)

class CarbonScenario(Base):
    __tablename__ = "carbon_scenarios"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), index=True); name = Column(String); measures = Column(JSON)
    created_by = Column(String); created = Column(DateTime, default=now)


class FinanceProgramme(Base):
    __tablename__ = "finance_programmes"
    id = Column(Integer, primary_key=True); name = Column(String); provider = Column(String); criteria = Column(JSON); active = Column(Boolean, default=True, nullable=False, server_default="1")
    created_by = Column(String); created = Column(DateTime, default=now)

class Listing(Base):
    __tablename__ = "listings"
    id = Column(Integer, primary_key=True); org_id = Column(Integer, ForeignKey("orgs.id"), index=True); kind = Column(String); title = Column(String); description = Column(Text)
    tags = Column(JSON, nullable=True); region = Column(String, nullable=True); contact_email = Column(String); active = Column(Boolean, default=True, nullable=False, server_default="1")
    created_by = Column(String); created = Column(DateTime, default=now)

class Enquiry(Base):
    __tablename__ = "enquiries"
    id = Column(Integer, primary_key=True); listing_id = Column(Integer, ForeignKey("listings.id"), index=True); from_user_id = Column(Integer, ForeignKey("users.id")); from_org_id = Column(Integer, ForeignKey("orgs.id"))
    message = Column(Text); created = Column(DateTime, default=now)

class MailTemplate(Base):   # admin-editable subject/body for the e-mail copy of one notification kind
    __tablename__ = "mail_templates"
    id = Column(Integer, primary_key=True); kind = Column(String, nullable=False); subject = Column(String); body = Column(Text); updated_by = Column(String); updated = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("kind", name="uq_mail_templates_kind"),)

class CustomRole(Base):   # restrict-only profile: the user keeps their base role's access minus the denied capabilities
    __tablename__ = "custom_roles"
    id = Column(Integer, primary_key=True); name = Column(String, nullable=False); base_role = Column(String, nullable=False); denied = Column(JSON, nullable=True)
    description = Column(Text); created_by = Column(String); created = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("name", name="uq_custom_roles_name"),)

class TenantPortal(Base):   # one public, no-login page per building for its occupants
    __tablename__ = "tenant_portals"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), nullable=False, unique=True, index=True)
    token = Column(String, unique=True, index=True); enabled = Column(Boolean, default=True, nullable=False, server_default="1")
    welcome = Column(Text, nullable=True); show_performance = Column(Boolean, default=False, nullable=False, server_default="0")
    created_by = Column(String); created = Column(DateTime, default=now)

class TenantRequest(Base):   # an occupant's report or suggestion (anonymous unless they choose to leave contact details)
    __tablename__ = "tenant_requests"
    id = Column(Integer, primary_key=True); building_id = Column(Integer, ForeignKey("buildings.id"), nullable=False, index=True)
    category = Column(String); zone = Column(String, nullable=True); message = Column(Text); contact = Column(String, nullable=True)
    status = Column(String, default="new"); note = Column(Text, nullable=True); handled_by = Column(String, nullable=True)
    client = Column(String, nullable=True, index=True); created = Column(DateTime, default=now); updated = Column(DateTime, nullable=True)

class CreditTask(Base):   # the applicant side's plan for one credit of an application: who does it, by when, how far it is (app/features_workplan.py)
    __tablename__ = "credit_tasks"
    __table_args__ = (UniqueConstraint("application_id", "credit_code", name="uq_credit_tasks_application_id_credit_code"),)
    id = Column(Integer, primary_key=True); application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, index=True)
    credit_code = Column(String, nullable=False)      # the code, not the credit id, so the plan survives a move to a newer framework version
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True); assigned_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    due = Column(String, nullable=True)               # ISO date
    status = Column(String, nullable=False, default="not_started", server_default="not_started")   # not_started | in_progress | blocked | done
    note = Column(Text, nullable=True); updated_by = Column(String, nullable=True); updated = Column(DateTime, default=now)
