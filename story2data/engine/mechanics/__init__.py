"""Registr mechanik. Vlastník: Michael. Klíč = Event.type."""
from story2data.engine.mechanics.marketing_campaign import MarketingCampaign
from story2data.engine.mechanics.price_war import CompetitorPriceWar
from story2data.engine.mechanics.supplier_delay import SupplierDelay

MECHANICS = {m.event_type: m for m in (SupplierDelay(), CompetitorPriceWar(), MarketingCampaign())}
