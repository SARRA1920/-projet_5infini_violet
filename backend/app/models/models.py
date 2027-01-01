import enum
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    JSON,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.encryption import EncryptedString


# ---------- Énumérations ----------
class UserRole(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"


class AssetType(str, enum.Enum):
    STOCK = "stock"          # actions
    BOND = "bond"            # obligations
    COMMODITY = "commodity"  # matières premières
    FOREX = "forex"          # devises


class TransactionSide(str, enum.Enum):
    BUY = "buy"
    SELL = "sell"


class PendingOrderType(str, enum.Enum):
    """Nature de l'ordre en attente dans le carnet d'ordre."""
    LIMIT = "limit"              # achat/vente dès que le cours atteint trigger_price
    STOP_LOSS = "stop_loss"      # clôture automatique si le cours descend au seuil
    TAKE_PROFIT = "take_profit"  # clôture automatique si le cours monte au seuil


class PendingOrderStatus(str, enum.Enum):
    PENDING = "pending"      # en attente, surveillé par le planificateur
    EXECUTED = "executed"    # condition atteinte, converti en Transaction
    CANCELLED = "cancelled"  # annulé par le joueur, ou fonds insuffisants au déclenchement


class BankType(str, enum.Enum):
    CONVENTIONAL = "conventional"
    NON_CONVENTIONAL = "non_conventional"


# ---------- Utilisateurs ----------
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.USER)
    # Compte bloqué par un administrateur : refusé au login, au refresh et sur toutes les routes
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Formation : niveau issu du QCM d'entrée (debutant / intermediaire / pro)
    level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    placement_score: Mapped[int | None] = mapped_column(nullable=True)
    placement_done_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Formation : date à laquelle le guide d'accueil a été terminé ou passé (une seule fois)
    guide_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Donnée personnelle chiffrée en base (Fernet) : lisible seulement avec ENCRYPTION_KEY
    phone_number: Mapped[str | None] = mapped_column(EncryptedString(255), nullable=True)

    portfolios: Mapped[list["Portfolio"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    password_resets: Mapped[list["PasswordReset"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class PasswordReset(Base):
    """Code à usage unique pour choisir un nouveau mot de passe."""

    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="password_resets")


# ---------- Actifs financiers ----------
class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # ex: AAPL
    name: Mapped[str] = mapped_column(String(150))
    asset_type: Mapped[AssetType] = mapped_column(Enum(AssetType))


# ---------- Historique de cours (données de marché journalières) ----------
class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("asset_id", "date", name="uq_price_asset_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    date: Mapped[date_type] = mapped_column(Date)
    open: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    high: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    low: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    close: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    asset: Mapped["Asset"] = relationship()


# ---------- Portefeuille ----------
class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(100), default="Portefeuille principal")
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("100000.00"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="portfolios")
    positions: Mapped[list["Position"]] = relationship(
        back_populates="portfolio", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="portfolio", cascade="all, delete-orphan"
    )


# ---------- Position : état actuel d'un actif dans un portefeuille ----------
class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("portfolio_id", "asset_id", name="uq_portfolio_asset"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal("0"))
    average_buy_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0"))
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # --- NEW: SL/TP for automatic execution ---
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)

    portfolio: Mapped["Portfolio"] = relationship(back_populates="positions")
    asset: Mapped["Asset"] = relationship()


# ---------- Transaction : historique immuable des ordres ----------
class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    side: Mapped[TransactionSide] = mapped_column(Enum(TransactionSide))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    # Gain ou perte réalisé par une vente (vide pour un achat) :
    # (prix de vente - prix moyen d'achat) x quantité
    realized_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    portfolio: Mapped["Portfolio"] = relationship(back_populates="transactions")
    asset: Mapped["Asset"] = relationship()


class PendingOrder(Base):
    """Carnet d'ordre : ordre en attente d'une condition de prix.

    Un planificateur en tâche de fond (APScheduler, voir app.core.scheduler)
    vérifie régulièrement ces ordres contre le dernier cours connu et les
    exécute via app.services.trading.place_order dès que la condition est
    remplie :
      - LIMIT achat  : exécuté si current_price <= trigger_price
      - LIMIT vente  : exécuté si current_price >= trigger_price
      - STOP_LOSS    : exécuté (vente) si current_price <= trigger_price
      - TAKE_PROFIT  : exécuté (vente) si current_price >= trigger_price
    """

    __tablename__ = "pending_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    side: Mapped[TransactionSide] = mapped_column(Enum(TransactionSide))
    order_type: Mapped[PendingOrderType] = mapped_column(Enum(PendingOrderType))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    trigger_price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    status: Mapped[PendingOrderStatus] = mapped_column(
        Enum(PendingOrderStatus), default=PendingOrderStatus.PENDING
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"), nullable=True)

    portfolio: Mapped["Portfolio"] = relationship()
    asset: Mapped["Asset"] = relationship()


class CouponPayment(Base):
    """Coupon obligataire versé : au plus un par position et par jour (contrainte unique)."""

    __tablename__ = "coupon_payments"
    __table_args__ = (UniqueConstraint("position_id", "paid_on", name="uq_coupon_position_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"))
    paid_on: Mapped[date_type] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ---------- Banque synthétique (module Stress Testing) ----------
class Bank(Base):
    __tablename__ = "banks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    bank_type: Mapped[BankType] = mapped_column(Enum(BankType))
    total_loans: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    total_deposits: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    equity_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    real_estate_share: Mapped[Decimal] = mapped_column(Numeric(5, 4))  # part des actifs, ex: 0.35
    capital_ratio: Mapped[Decimal] = mapped_column(Numeric(6, 4))      # ratio de solvabilité


# ---------- Formation : salles de crise ----------
class CrisisRun(Base):
    """Une tentative d'un joueur dans une salle de crise (portefeuille virtuel à part)."""

    __tablename__ = "crisis_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    crisis_key: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / finished / timeout
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, default=0)
    cash: Mapped[float] = mapped_column(Float)
    positions: Mapped[dict] = mapped_column(JSON, default=dict)        # {symbole: quantité}
    equity_curve: Mapped[list] = mapped_column(JSON, default=list)    # valeur du portefeuille à la fin de chaque jour
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)


class MultiplayerRoom(Base):
    """Salle Type 4 : la meme logique de choc + suite IA que la salle Type 3 (module
    shock_timeline), mais la trajectoire est UNIQUE et PARTAGEE par tous les joueurs de la
    salle. Le jour commun avance automatiquement (minuteur cote serveur), pas par un clic
    individuel."""

    __tablename__ = "multiplayer_rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)  # code a partager
    host_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    market: Mapped[str] = mapped_column(String(20), default="stock")  # type d'actif choisi (stock/bond/commodity/forex)
    symbol: Mapped[str] = mapped_column(String(20))  # l'actif qui subit le choc + suite IA
    # Autres actifs du meme marche, tradables normalement (vraies donnees, pas de choc) :
    # fixes a la creation de la salle, pour que tous les joueurs voient la meme liste.
    watchlist: Mapped[list] = mapped_column(JSON, default=list)
    window_start: Mapped[date_type] = mapped_column(Date)
    shock_pct: Mapped[float] = mapped_column(Float)
    shock_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / finished
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, default=0)  # jour commun a tous
    tick_seconds: Mapped[int] = mapped_column(Integer, default=15)  # intervalle du minuteur
    next_tick_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    participants: Mapped[list["RoomParticipant"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )
    trade_events: Mapped[list["RoomTradeEvent"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )


class RoomParticipant(Base):
    """Portefeuille d'un joueur a l'interieur d'une salle Type 4 : chaque joueur a son propre
    cash/positions/score, mais tous avancent sur le meme jour (day_index de la salle)."""

    __tablename__ = "room_participants"
    __table_args__ = (UniqueConstraint("room_id", "user_id", name="uq_room_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("multiplayer_rooms.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime)
    cash: Mapped[float] = mapped_column(Float)
    positions: Mapped[dict] = mapped_column(JSON, default=dict)
    equity_curve: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Stop-loss / take-profit par actif detenu (plusieurs actifs tradables desormais) :
    # {"SYMBOLE": {"stop_loss": prix, "take_profit": prix}}.
    risk_thresholds: Mapped[dict] = mapped_column(JSON, default=dict)

    room: Mapped["MultiplayerRoom"] = relationship(back_populates="participants")


class RoomTradeEvent(Base):
    """Journal des ordres passes dans une salle Type 4, utilise pour le fil d'activite en
    direct (et pour permettre a un joueur qui se reconnecte de rattraper l'historique)."""

    __tablename__ = "room_trade_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("multiplayer_rooms.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    user_name: Mapped[str] = mapped_column(String(120))
    # Actif concerne par cet ordre (plusieurs actifs tradables desormais dans une salle).
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    side: Mapped[str] = mapped_column(String(4))  # buy / sell
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    day_index: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    # Rempli uniquement pour une vente déclenchée automatiquement (stop-loss / take-profit) ;
    # null pour un ordre passé manuellement par le joueur.
    note: Mapped[str | None] = mapped_column(String(40), nullable=True)

    room: Mapped["MultiplayerRoom"] = relationship(back_populates="trade_events")


# ---------- Salles de stratégie ----------
class StrategyRun(Base):
    """Une tentative d'un joueur dans une salle de stratégie (rejeu de vraies données BVMT)."""

    __tablename__ = "strategy_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    strategy_key: Mapped[str] = mapped_column(String(30))
    symbol: Mapped[str] = mapped_column(String(20))
    window_start: Mapped[date_type] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / finished
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, default=0)
    cash: Mapped[float] = mapped_column(Float)
    positions: Mapped[dict] = mapped_column(JSON, default=dict)          # {symbole: quantité}
    position_opened_day: Mapped[dict] = mapped_column(JSON, default=dict)  # {symbole: jour d'achat}
    equity_curve: Mapped[list] = mapped_column(JSON, default=list)
    violations: Mapped[list] = mapped_column(JSON, default=list)         # [{day, message}]
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)



# ---------- Salles de jeu : Type 1, vraie crise tirée au hasard ----------
class EventRun(Base):
    """Une tentative dans la salle Type 1 (rejeu d'une vraie crise BVMT, tirée au hasard)."""

    __tablename__ = "event_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    event_key: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / finished
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, default=0)
    cash: Mapped[float] = mapped_column(Float)
    positions: Mapped[dict] = mapped_column(JSON, default=dict)
    equity_curve: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)




# ---------- Salles de jeu : Type 3, choc + suite de la courbe calculée par l'IA ----------
class AiRun(Base):
    """Une tentative dans la salle Type 3 : un choc brutal est appliqué sur une vraie courbe
    de prix, puis l'IA (modèle stochastique calibré par le module de prédiction) calcule la
    suite de la courbe. Le joueur joue ensuite sur cette suite générée, jour par jour."""

    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(20))
    window_start: Mapped[date_type] = mapped_column(Date)
    shock_pct: Mapped[float] = mapped_column(Float)
    # Jour reel (1-based) ou le choc tombe ; tire au hasard entre SHOCK_DAY_MIN et
    # SHOCK_DAY_MAX a chaque partie, pour que le joueur ne sache jamais a l'avance quand.
    shock_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / finished / abandoned
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, default=0)
    cash: Mapped[float] = mapped_column(Float)
    positions: Mapped[dict] = mapped_column(JSON, default=dict)
    equity_curve: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)


# ---------- Sécurité : journal d'audit ----------
class AuditLog(Base):
    """Trace des opérations sensibles (connexion, ordres, changements de rôle...)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Nullable : on garde le log si l'utilisateur est supprimé, et on peut
    # tracer une tentative de connexion échouée (utilisateur inconnu).
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    operation_type: Mapped[str] = mapped_column(String(50), index=True)  # LOGIN, LOGIN_FAILED, ORDER_CREATE...
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)  # 45 = taille max d'une IPv6


# ---------- Analyse fondamentale : comptes annuels des sociétés cotées ----------
class FinancialStatement(Base):
    """Chiffres clés d'un exercice comptable, saisis depuis les états financiers publiés.

    Montants en unité monétaire de cotation (dinars pour la BVMT), pas en milliers.
    """

    __tablename__ = "financial_statements"
    __table_args__ = (UniqueConstraint("asset_id", "fiscal_year", name="uq_statement_asset_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    fiscal_year: Mapped[int] = mapped_column(Integer)
    sector: Mapped[str] = mapped_column(String(60), index=True)          # ex : Banques, Assurances
    revenue: Mapped[Decimal] = mapped_column(Numeric(20, 2))             # chiffre d'affaires / PNB
    net_income: Mapped[Decimal] = mapped_column(Numeric(20, 2))          # résultat net part du groupe
    total_equity: Mapped[Decimal] = mapped_column(Numeric(20, 2))        # capitaux propres
    total_debt: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), nullable=True)  # dettes financières
    shares_outstanding: Mapped[int] = mapped_column(BigInteger)          # nombre d'actions
    dividend_per_share: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)

    asset: Mapped["Asset"] = relationship()


# ---------- Formation : scores des formations thématiques (IA, Actuariat) ----------
class FormationScore(Base):
    """Meilleure tentative d'un utilisateur à une formation thématique.

    Contrairement au QCM de placement (une seule passation, fixe le niveau),
    les formations thématiques sont répétables : on ne conserve que le
    meilleur score et le nombre de tentatives, pour l'affichage dans la
    liste des formations.
    """

    __tablename__ = "formation_scores"
    __table_args__ = (UniqueConstraint("user_id", "theme", name="uq_formation_score_user_theme"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    theme: Mapped[str] = mapped_column(String(30))          # "ia" | "actuariat"
    best_score: Mapped[int] = mapped_column(Integer)        # meilleure note obtenue
    max_score: Mapped[int] = mapped_column(Integer)         # note maximale possible du thème
    attempts: Mapped[int] = mapped_column(Integer, default=1)  # nombre de tentatives
    last_done_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship()


# ---------- Alertes : prix, protection manuelle et notifications ----------
class PriceAlert(Base):
    """Alerte de prix one-shot et notification de déclenchement.

    Trois usages, une seule table :
    - **alerte libre** (label "alert") : « préviens-moi quand AAPL passe
      au-dessus / en dessous de X », créée depuis la page Marchés ;
    - **protection manuelle** (label "stop_loss" / "take_profit") : même
      idée, posée sur une position détenue quand l'utilisateur préfère
      être averti plutôt que laissée au moteur automatique ;
    - **notification système** (label "auto_close") : ligne créée par le
      planificateur quand le stop-loss / take-profit automatique d'une
      position (colonnes Position.stop_loss / take_profit) a clôturé la
      position — pour que la cloche raconte ce qui s'est passé hors écran.

    Au déclenchement (services/alerts.py, appelé par le planificateur du
    carnet d'ordre) : action "notify" -> la ligne devient une notification
    (active=False, seen=False) ; action "auto_sell" -> une vente au dernier
    cours connu est exécutée via place_order (quantité limitée à la position
    réellement détenue), puis la ligne devient une notification.
    """

    __tablename__ = "price_alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(20))                     # ex. "AAPL"
    direction: Mapped[str] = mapped_column(String(10))                  # "above" | "below"
    threshold: Mapped[Decimal] = mapped_column(Numeric(18, 4))          # seuil déclencheur
    action: Mapped[str] = mapped_column(String(12), default="notify")   # "notify" | "auto_sell"
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)  # qty à vendre (auto_sell), None = toute la position
    label: Mapped[str] = mapped_column(String(20), default="alert")     # alert | stop_loss | take_profit | auto_close

    active: Mapped[bool] = mapped_column(Boolean, default=True)         # False dès le déclenchement
    seen: Mapped[bool] = mapped_column(Boolean, default=False)          # cloche : lue ou non
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    triggered_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    executed_quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)  # vente auto réellement exécutée
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship()