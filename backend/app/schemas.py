"""Schemas Pydantic — validação de entrada e forma das respostas da API."""
from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, EmailStr, Field, ConfigDict


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Users ----------
class UserOut(ORMBase):
    id: str
    email: str
    full_name: str
    phone: Optional[str] = None
    landline_phone: Optional[str] = None
    role: str
    is_active: bool
    nif: Optional[str] = None
    correspondence_address: Optional[str] = None
    iban: Optional[str] = None
    notes: Optional[str] = None
    privacy_ack_version: Optional[str] = None
    privacy_ack_at: Optional[datetime] = None


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str
    phone: Optional[str] = None
    role: str = "owner"


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None  # também muda o email de login (se a pessoa já tiver conta)
    full_name: Optional[str] = None
    phone: Optional[str] = None
    landline_phone: Optional[str] = None
    is_active: Optional[bool] = None
    nif: Optional[str] = None
    correspondence_address: Optional[str] = None
    iban: Optional[str] = None
    notes: Optional[str] = None


# ---------- Condominium ----------
class CondominiumCreate(BaseModel):
    name: str
    nif: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    municipality: Optional[str] = None
    iban: Optional[str] = None
    construction_year: Optional[int] = None
    registry_number: Optional[str] = None
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None
    external_management_name: Optional[str] = None
    external_management_contact: Optional[str] = None
    max_upload_mb: int = Field(5, ge=1, le=20)  # tamanho máximo das fotos, em MB


class FractionSetup(BaseModel):
    """Uma fração criada logo com o condomínio (e, opcionalmente, o seu proprietário)."""
    identifier: str = Field(min_length=1, max_length=40)
    permilagem: float = Field(gt=0)
    fraction_type: str = "habitação"
    owner_name: Optional[str] = None
    owner_email: Optional[EmailStr] = None
    owner_phone: Optional[str] = None


class CondominiumSetup(CondominiumCreate):
    """Criação de um condomínio já com as frações e proprietários."""
    fractions: List[FractionSetup] = Field(default_factory=list, max_length=500)


class CondominiumOut(ORMBase):
    id: str
    name: str
    nif: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    municipality: Optional[str] = None
    iban: Optional[str] = None
    construction_year: Optional[int] = None
    registry_number: Optional[str] = None
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None
    external_management_name: Optional[str] = None
    external_management_contact: Optional[str] = None
    max_upload_mb: Optional[int] = 5
    created_at: datetime


# ---------- Fraction ----------
class FractionCreate(BaseModel):
    identifier: str
    permilagem: float = Field(gt=0)
    fraction_type: str = "habitação"
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None


class FractionOut(ORMBase):
    id: str
    condominium_id: str
    identifier: str
    permilagem: float
    fraction_type: str
    is_active: bool
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None
    has_insurance_document: bool = False
    billing_mode: Optional[str] = "split"  # split = repartir pelos proprietários; single = um só responsável
    billing_owner_link_id: Optional[str] = None


class FractionBillingUpdate(BaseModel):
    billing_mode: str  # split | single
    billing_owner_link_id: Optional[str] = None  # em single: o responsável (vazio = contacto principal)


class FractionOwnerCreate(BaseModel):
    # Indica user_id (se já souberes o id) OU email (recomendado — convida mesmo que
    # a pessoa ainda não tenha criado conta; a associação completa-se sozinha quando
    # ela se registar com esse email).
    user_id: Optional[str] = None
    email: Optional[EmailStr] = None
    ownership_share: Optional[float] = Field(None, gt=0, le=1)  # vazio = repartir por igual
    is_primary_contact: bool = True
    confirm_shared: bool = False  # confirmar que a fração passa a ter mais de um proprietário


class FractionOwnerOut(ORMBase):
    id: str
    fraction_id: str
    user_id: Optional[str] = None
    invited_email: Optional[str] = None
    ownership_share: float
    is_primary_contact: bool
    user: Optional[UserOut] = None


# ---------- Diretório de condóminos (ficha do admin) ----------
class OwnerFractionLink(BaseModel):
    id: str  # id da associação fraction_owner (para remover/gerir)
    fraction_id: str
    fraction_identifier: str
    ownership_share: float
    is_primary_contact: bool
    permilagem: float = 0  # permilagem da fração no prédio
    owned_permilagem: float = 0  # parte desta pessoa: permilagem × quota de propriedade
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None
    has_insurance_document: bool = False


class OwnerDirectoryEntry(BaseModel):
    id: str  # id do utilizador, ou "pending-<link_id>" se ainda for só um convite
    email: str
    full_name: str
    phone: Optional[str] = None
    is_active: bool = True
    is_pending: bool = False
    has_login: bool = False  # já criou conta / já entrou na app
    landline_phone: Optional[str] = None
    nif: Optional[str] = None
    correspondence_address: Optional[str] = None
    iban: Optional[str] = None
    notes: Optional[str] = None
    fractions: List[OwnerFractionLink] = []
    total_permilagem: float = 0  # soma da permilagem de todas as frações dele neste condomínio
    invite_status: Optional[str] = None  # invited | reset_sent (só na resposta de "adicionar")
    invite_error: Optional[str] = None


class AccessPassword(BaseModel):
    password: str = Field(min_length=8, max_length=72)


class OwnerFractionAssign(BaseModel):
    """Associar um condómino já registado a (mais) uma fração, ou alterar a associação."""
    fraction_id: str
    ownership_share: Optional[float] = Field(None, gt=0, le=1)  # vazio = repartir por igual
    is_primary_contact: bool = True
    confirm_shared: bool = False


class PlatformOwnerCondo(BaseModel):
    condominium_id: str
    condominium_name: str
    fractions: List[str] = []
    permilagem: float = 0


class PlatformOwnerEntry(BaseModel):
    id: str
    email: str
    full_name: str
    phone: Optional[str] = None
    nif: Optional[str] = None
    is_active: bool = True
    has_login: bool = False
    created_at: Optional[datetime] = None
    condominiums: List[PlatformOwnerCondo] = []
    unassigned: bool = False  # sem nenhuma fração em nenhum condomínio


class OwnerProfile(BaseModel):
    """Dados da ficha de um condómino (criar a partir do ecrã Condóminos ou completar um convite)."""
    email: EmailStr
    full_name: str
    phone: Optional[str] = None
    landline_phone: Optional[str] = None
    nif: Optional[str] = None
    correspondence_address: Optional[str] = None
    iban: Optional[str] = None
    notes: Optional[str] = None


class OwnerCreate(OwnerProfile):
    fraction_id: str
    ownership_share: Optional[float] = Field(None, gt=0, le=1)  # vazio = repartir por igual com os outros proprietários
    is_primary_contact: bool = True
    send_invite: bool = False  # enviar convite por email para criar conta
    confirm_shared: bool = False


class FractionTransfer(BaseModel):
    """Mudar o proprietário de uma fração (ex: venda): os proprietários atuais deixam de
    estar associados e fica o novo."""
    email: EmailStr
    full_name: Optional[str] = None  # obrigatório se ainda não houver ficha com este email
    phone: Optional[str] = None


class FractionInsuranceUpdate(BaseModel):
    insurance_company: Optional[str] = None
    insurance_policy_number: Optional[str] = None
    insurance_valid_until: Optional[date] = None
    insurance_document_url: Optional[str] = None  # referência devolvida pelo upload (sb://…); null = remover


# ---------- Budget ----------
class BudgetCreate(BaseModel):
    year: int
    total_amount: float = Field(gt=0)
    reserve_fund_percent: float = 10.0
    notes: Optional[str] = None


class BudgetOut(ORMBase):
    id: str
    condominium_id: str
    year: int
    total_amount: float
    reserve_fund_percent: float
    approved_at: Optional[date] = None
    notes: Optional[str] = None


# ---------- Quota ----------
class QuotaGenerateRequest(BaseModel):
    reference_month: date
    due_day: int = 8
    force: bool = False


class QuotaLineOut(ORMBase):
    id: str
    charge_type_id: Optional[str] = None
    name: str
    category: str
    amount: float


class QuotaOut(ORMBase):
    id: str
    fraction_id: str
    reference_month: date
    due_date: date
    base_amount: float
    late_fee_amount: float
    amount_paid: float
    status: str
    late_fee_waived: bool
    late_fee_applied_at: Optional[datetime] = None
    kind: str = "regular"
    description: Optional[str] = None
    owner_link_id: Optional[str] = None
    billed_to: Optional[str] = None
    lines: List[QuotaLineOut] = []


# ---------- Rubricas das quotas ----------
class ChargeTypeCreate(BaseModel):
    name: str = Field(min_length=1)
    category: str = "outra"  # ordinaria | fundo_reserva | extraordinaria | outra
    method: str = "permilagem"  # orcamento | percentagem | permilagem | igual | fixo | manual
    value: float = Field(0, ge=0)
    recurring: bool = True
    frequency: str = "mensal"  # mensal | trimestral | semestral | anual (só nas recorrentes)
    start_month: Optional[date] = None
    active: bool = True
    position: int = 0
    # cálculo manual: valor de cada fração {fraction_id: €}; vazio/0 = não paga
    manual_amounts: Optional[dict] = None


class ChargeTypeOut(ORMBase):
    id: str
    name: str
    category: str
    method: str
    value: float
    recurring: bool
    frequency: Optional[str] = "mensal"
    start_month: Optional[date] = None
    active: bool
    position: int = 0


class FractionChargeSet(BaseModel):
    mode: str  # normal | isento | valor
    amount: Optional[float] = Field(None, ge=0)


class FractionChargeOut(ORMBase):
    fraction_id: str
    charge_type_id: str
    mode: str
    amount: Optional[float] = None


class ExtraQuotaCreate(BaseModel):
    charge_type_id: str
    name: Optional[str] = None  # por defeito, o nome da rubrica
    total_amount: float = Field(0, ge=0)  # total a repartir (ou valor por fração, se method=fixo; ignorado em manual)
    method: str = "permilagem"  # permilagem | igual | fixo | manual
    reference_month: date
    due_date: date
    fraction_ids: Optional[List[str]] = None  # vazio = todas as frações


class QuotaWithFraction(QuotaOut):
    fraction_identifier: Optional[str] = None
    owner_name: Optional[str] = None  # responsável por esta cobrança
    owner_user_id: Optional[str] = None
    total_due: Optional[float] = None
    payments: Optional[List[dict]] = None  # só quando pedido (include_payments)


class InvoiceCreate(BaseModel):
    """Fatura avulsa a uma fração."""
    fraction_id: str
    description: str = Field(min_length=1, max_length=200)
    amount: float = Field(gt=0, le=10000000)
    due_date: date
    reference_month: Optional[date] = None  # por defeito, o mês do vencimento
    responsible: Optional[str] = None  # vazio = como a fração está configurada; "split"; ou id do proprietário


# ---------- Payment ----------
class PaymentCreate(BaseModel):
    amount: float = Field(gt=0)
    paid_at: date = Field(default_factory=date.today)
    method: str = "transferência"
    reference: Optional[str] = None
    notes: Optional[str] = None


class PaymentOut(ORMBase):
    id: str
    quota_id: str
    amount: float
    paid_at: date
    method: str
    reference: Optional[str] = None


# ---------- Late fee config ----------
class ManualLateFee(BaseModel):
    amount: float = Field(ge=0, le=100000)
    note: Optional[str] = None


class LateFeeConfigUpdate(BaseModel):
    enabled: bool = True
    grace_period_days: int = 8
    fee_type: str = "percentage"  # fixed | percentage
    fee_value: float = 10.0
    max_fee_amount: Optional[float] = None


class LateFeeConfigOut(ORMBase):
    id: str
    condominium_id: str
    enabled: bool
    grace_period_days: int
    fee_type: str
    fee_value: float
    max_fee_amount: Optional[float] = None


# ---------- Reminder config ----------
class ReminderConfigCreate(BaseModel):
    days_after_due: int = Field(gt=0)
    enabled: bool = True
    channel: str = "email"
    message_template: str = "A sua quota de {mes} está em atraso. Valor em dívida: {valor}€."


class ReminderConfigOut(ORMBase):
    id: str
    condominium_id: str
    days_after_due: int
    enabled: bool
    channel: str
    message_template: str


class ReminderLogOut(ORMBase):
    id: str
    quota_id: str
    sent_at: datetime
    channel: str
    delivery_status: str


# ---------- Expense / Supplier / Contract ----------
class SupplierCreate(BaseModel):
    name: str
    nif: Optional[str] = None
    category: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None


class SupplierOut(ORMBase):
    id: str
    condominium_id: str
    name: str
    nif: Optional[str] = None
    category: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None


class ContractCreate(BaseModel):
    supplier_id: str
    title: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    renewal_alert_days: int = Field(30, ge=0, le=365)
    annual_value: Optional[float] = Field(None, ge=0)
    document_url: Optional[str] = None  # referência do upload (sb://…) ou link externo


class ContractOut(ORMBase):
    id: str
    supplier_id: str
    title: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    renewal_alert_days: int
    annual_value: Optional[float] = None
    has_document: bool = False
    supplier_name: Optional[str] = None


class ExpenseCreate(BaseModel):
    supplier_id: Optional[str] = None
    category: str
    description: Optional[str] = None
    amount: float = Field(gt=0)
    expense_date: date = Field(default_factory=date.today)
    invoice_reference: Optional[str] = None


class ExpenseOut(ORMBase):
    id: str
    condominium_id: str
    supplier_id: Optional[str] = None
    category: str
    description: Optional[str] = None
    amount: float
    expense_date: date
    invoice_reference: Optional[str] = None


# ---------- Occurrence ----------
class OccurrenceCreate(BaseModel):
    fraction_id: Optional[str] = None
    title: str
    description: Optional[str] = None
    photo_url: Optional[str] = None
    priority: str = "normal"


class OccurrenceUpdateCreate(BaseModel):
    status: str
    note: Optional[str] = None


class OccurrenceUpdateOut(ORMBase):
    id: str
    status: str
    note: Optional[str] = None
    created_at: datetime


class OccurrenceOut(ORMBase):
    id: str
    condominium_id: str
    fraction_id: Optional[str] = None
    reported_by: Optional[str] = None
    title: str
    description: Optional[str] = None
    photo_url: Optional[str] = None
    status: str
    priority: str
    created_at: datetime
    resolved_at: Optional[datetime] = None
    updates: List[OccurrenceUpdateOut] = []
    fraction_identifier: Optional[str] = None  # None = zona comum
    reported_by_me: bool = False
    reporter_name: Optional[str] = None  # quem publicou (ou "Administração do condomínio")


# ---------- Assembly / Proxy / Vote ----------
class AssemblyCreate(BaseModel):
    title: str
    assembly_type: str = "ordinária"
    scheduled_at: datetime
    location: Optional[str] = None


class AssemblyOut(ORMBase):
    id: str
    condominium_id: str
    title: str
    assembly_type: str
    scheduled_at: datetime
    location: Optional[str] = None
    status: str


class AgendaItemCreate(BaseModel):
    order: int = 0
    title: str
    description: Optional[str] = None
    requires_vote: bool = True


class AgendaItemOut(ORMBase):
    id: str
    assembly_id: str
    order: int
    title: str
    description: Optional[str] = None
    requires_vote: bool


class ProxyCreate(BaseModel):
    fraction_id: str
    proxy_holder_name: str
    proxy_holder_user_id: Optional[str] = None
    document_url: Optional[str] = None
    is_standing: bool = False


class ProxyOut(ORMBase):
    id: str
    assembly_id: str
    fraction_id: str
    proxy_holder_name: str
    status: str
    is_standing: bool


class VoteCreate(BaseModel):
    fraction_id: str
    choice: str  # favor | against | abstain
    cast_via_proxy: bool = False


class VoteOut(ORMBase):
    id: str
    agenda_item_id: str
    fraction_id: str
    choice: str
    cast_via_proxy: bool
    permilagem_at_vote: float


# ---------- Documents / Communications ----------
class DocumentCreate(BaseModel):
    title: str
    category: Optional[str] = None
    file_url: str
    expires_at: Optional[date] = None


class DocumentOut(ORMBase):
    id: str
    condominium_id: str
    title: str
    category: Optional[str] = None
    file_url: str  # para ficheiros anexados: link temporário (válido 1 hora)
    is_file: bool = False  # True = ficheiro anexado na app; False = link externo
    expires_at: Optional[date] = None
    created_at: datetime


class CommunicationCreate(BaseModel):
    title: str
    body: str


class CommunicationOut(ORMBase):
    id: str
    condominium_id: str
    title: str
    body: str
    created_at: datetime


# ---------- Dashboard ----------
class DashboardSummary(BaseModel):
    condominium_id: str
    total_overdue_amount: float
    overdue_quota_count: int
    fractions_in_debt: int
    pending_occurrences: int
    upcoming_assembly: Optional[AssemblyOut] = None
    documents_expiring_soon: List[DocumentOut] = []
    contracts_expiring_soon: List[ContractOut] = []
    this_month_collected: float
    this_month_expected: float
    maintenance_overdue: int = 0
    maintenance_due_soon: int = 0


# ---------- Assembleias: presenças marcadas pelo admin ----------
class AttendanceSet(BaseModel):
    attendance_type: str  # present | proxy | absent
    proxy_holder_name: Optional[str] = None


# ---------- Manutenção (preventiva / corretiva) ----------
class MaintenanceTaskCreate(BaseModel):
    title: str = Field(min_length=1)
    category: str = "outro"
    kind: str = "preventiva"  # preventiva | corretiva
    supplier_id: Optional[str] = None
    frequency: str = "unica"  # unica, semanal, mensal, trimestral, semestral, anual, bienal
    last_done: Optional[date] = None
    next_due: Optional[date] = None
    estimated_cost: Optional[float] = None
    notes: Optional[str] = None
    active: bool = True


class MaintenanceTaskOut(ORMBase):
    id: str
    condominium_id: str
    title: str
    category: str
    kind: str
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    frequency: str
    last_done: Optional[date] = None
    next_due: Optional[date] = None
    estimated_cost: Optional[float] = None
    notes: Optional[str] = None
    active: bool
    source: Optional[str] = "manual"
    created_at: Optional[datetime] = None


class MaintenanceDone(BaseModel):
    done_at: date = Field(default_factory=date.today)
    cost: Optional[float] = None
    notes: Optional[str] = None
    register_expense: bool = False


class MaintenanceLogOut(ORMBase):
    id: str
    task_id: str
    done_at: date
    cost: Optional[float] = None
    notes: Optional[str] = None
    expense_id: Optional[str] = None
    created_at: Optional[datetime] = None


# ---------- Política de privacidade (RGPD) ----------
class PrivacyEntity(BaseModel):
    """Identificação da entidade que explora a plataforma, mostrada na política de privacidade."""
    entity_name: Optional[str] = None
    entity_nif: Optional[str] = None
    # outro responsável (a plataforma pode ser explorada por duas pessoas/entidades, em pé de igualdade)
    entity2_name: Optional[str] = None
    entity2_nif: Optional[str] = None
    entity_address: Optional[str] = None
    privacy_email: Optional[str] = None
    privacy_phone: Optional[str] = None
    dpo_name: Optional[str] = None  # encarregado de proteção de dados, se existir
    dpo_email: Optional[str] = None
    data_location: Optional[str] = None  # onde ficam alojados os dados (ex: "União Europeia (Irlanda)")
    transfers_outside_eu: bool = False  # algum prestador trata dados fora do EEE?


class PrivacyAck(BaseModel):
    version: str = Field(min_length=1, max_length=40)
