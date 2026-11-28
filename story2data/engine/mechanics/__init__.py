"""Registr mechanik. Vlastník: Michael. Klíč = Event.type."""
from story2data.engine.mechanics.demand_shift import DemandShift
from story2data.engine.mechanics.marketing_campaign import MarketingCampaign
from story2data.engine.mechanics.price_change import PriceChange
from story2data.engine.mechanics.price_war import CompetitorPriceWar
from story2data.engine.mechanics.supplier_delay import SupplierDelay

MECHANICS = {m.event_type: m for m in (SupplierDelay(), CompetitorPriceWar(), MarketingCampaign(),
                                       DemandShift(), PriceChange())}
