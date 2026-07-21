"""finforge LLM-driven runtime agents.

NOT to be confused with Claude Code subagents (`.claude/agents/`). Those are
SDLC personas. These are runtime LangGraph nodes that read state and produce
typed AgentResult outputs.
"""

from finforge_agents.analysts.fundamentals import FundamentalsAnalyst
from finforge_agents.analysts.news import NewsAnalyst
from finforge_agents.analysts.sentiment import SentimentAnalyst
from finforge_agents.analysts.technical import TechnicalAnalyst
from finforge_agents.portfolio_manager import PortfolioManager, PortfolioOutput
from finforge_agents.researchers.bear import BearCase, BearResearcher
from finforge_agents.researchers.bull import BullCase, BullResearcher
from finforge_agents.risk_manager import RiskManager, RiskOutput
from finforge_agents.trader import TraderComposer, TraderProposal

__all__ = [
    "BearCase",
    "BearResearcher",
    "BullCase",
    "BullResearcher",
    "FundamentalsAnalyst",
    "NewsAnalyst",
    "PortfolioManager",
    "PortfolioOutput",
    "RiskManager",
    "RiskOutput",
    "SentimentAnalyst",
    "TechnicalAnalyst",
    "TraderComposer",
    "TraderProposal",
]
