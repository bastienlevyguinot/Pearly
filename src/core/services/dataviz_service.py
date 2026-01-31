"""
Service DataViz - Visualisation des données

Génère des données pour visualisations:
- Dashboard analytics
- Métriques de performance
- Analyse des conversations
- Graphiques Knowledge Graph
- Heatmaps et tendances

Compatible avec: Chart.js, Plotly, D3.js
"""

from datetime import datetime, timedelta
from typing import Optional
from dataclasses import dataclass, field
from collections import Counter
import json


@dataclass
class ChartData:
    """Structure de données pour graphiques"""
    chart_type: str  # line, bar, pie, doughnut, scatter, heatmap, sankey, network
    title: str
    labels: list[str] = field(default_factory=list)
    datasets: list[dict] = field(default_factory=list)
    options: dict = field(default_factory=dict)
    
    def to_chartjs(self) -> dict:
        """Format Chart.js"""
        return {
            "type": self.chart_type,
            "data": {
                "labels": self.labels,
                "datasets": self.datasets,
            },
            "options": {
                "responsive": True,
                "plugins": {
                    "title": {
                        "display": True,
                        "text": self.title,
                    }
                },
                **self.options
            }
        }
    
    def to_plotly(self) -> dict:
        """Format Plotly"""
        traces = []
        for ds in self.datasets:
            trace = {
                "x": self.labels,
                "y": ds.get("data", []),
                "name": ds.get("label", ""),
                "type": self._chartjs_to_plotly_type(self.chart_type),
            }
            if "backgroundColor" in ds:
                trace["marker"] = {"color": ds["backgroundColor"]}
            traces.append(trace)
        
        return {
            "data": traces,
            "layout": {
                "title": self.title,
                **self.options
            }
        }
    
    def _chartjs_to_plotly_type(self, chart_type: str) -> str:
        mapping = {
            "line": "scatter",
            "bar": "bar",
            "pie": "pie",
            "doughnut": "pie",
            "scatter": "scatter",
        }
        return mapping.get(chart_type, "scatter")


# =============================================================================
# COULEURS AGRICA
# =============================================================================

AGRICA_COLORS = {
    "primary": "#1E3A5F",      # Bleu foncé
    "secondary": "#4A90A4",    # Bleu moyen
    "accent": "#7CB342",       # Vert
    "warning": "#FFA726",      # Orange
    "error": "#EF5350",        # Rouge
    "success": "#66BB6A",      # Vert succès
    "info": "#29B6F6",         # Bleu info
    "neutral": "#78909C",      # Gris
    
    # Palettes
    "blues": ["#1E3A5F", "#2E5077", "#4A90A4", "#6BB3C7", "#A8D8EA"],
    "greens": ["#33691E", "#558B2F", "#7CB342", "#9CCC65", "#C5E1A5"],
    "mixed": ["#1E3A5F", "#7CB342", "#FFA726", "#29B6F6", "#AB47BC"],
}


class DataVizService:
    """
    Service de génération de visualisations.
    
    Méthodes:
    - dashboard_*: Données pour dashboard principal
    - analytics_*: Analyses approfondies
    - kg_*: Visualisation Knowledge Graph
    """
    
    def __init__(self):
        self.colors = AGRICA_COLORS
    
    # =========================================================================
    # DASHBOARD OVERVIEW
    # =========================================================================
    
    async def dashboard_kpis(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> dict:
        """
        KPIs principaux pour le dashboard.
        """
        start_date = datetime.utcnow() - timedelta(days=days)
        
        # Récupérer les données (simulées si pas de db)
        stats = await self._get_org_stats(organization_id, start_date, db_client)
        
        return {
            "period": f"Derniers {days} jours",
            "kpis": [
                {
                    "id": "total_sessions",
                    "label": "Sessions",
                    "value": stats["total_sessions"],
                    "change": stats.get("sessions_change", 0),
                    "trend": "up" if stats.get("sessions_change", 0) >= 0 else "down",
                    "icon": "chat",
                },
                {
                    "id": "avg_certitude",
                    "label": "Certitude moyenne",
                    "value": f"{stats['avg_certitude']:.1%}",
                    "change": stats.get("certitude_change", 0),
                    "trend": "up" if stats.get("certitude_change", 0) >= 0 else "down",
                    "icon": "verified",
                },
                {
                    "id": "escalation_rate",
                    "label": "Taux d'escalation",
                    "value": f"{stats['escalation_rate']:.1%}",
                    "change": stats.get("escalation_change", 0),
                    "trend": "down" if stats.get("escalation_change", 0) <= 0 else "up",  # Down is good
                    "icon": "support_agent",
                },
                {
                    "id": "satisfaction",
                    "label": "Satisfaction",
                    "value": f"{stats['satisfaction_rate']:.1%}",
                    "change": stats.get("satisfaction_change", 0),
                    "trend": "up" if stats.get("satisfaction_change", 0) >= 0 else "down",
                    "icon": "thumb_up",
                },
            ]
        }
    
    async def dashboard_sessions_over_time(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Graphique des sessions dans le temps.
        """
        # Générer les dates
        labels = []
        sessions_data = []
        escalations_data = []
        
        for i in range(days, 0, -1):
            date = datetime.utcnow() - timedelta(days=i)
            labels.append(date.strftime("%d/%m"))
            
            # En production: requête DB
            sessions_data.append(await self._get_sessions_count(organization_id, date, db_client))
            escalations_data.append(await self._get_escalations_count(organization_id, date, db_client))
        
        return ChartData(
            chart_type="line",
            title="Sessions et Escalations",
            labels=labels,
            datasets=[
                {
                    "label": "Sessions",
                    "data": sessions_data,
                    "borderColor": self.colors["primary"],
                    "backgroundColor": self.colors["primary"] + "20",
                    "fill": True,
                    "tension": 0.4,
                },
                {
                    "label": "Escalations",
                    "data": escalations_data,
                    "borderColor": self.colors["warning"],
                    "backgroundColor": self.colors["warning"] + "20",
                    "fill": True,
                    "tension": 0.4,
                }
            ],
            options={
                "scales": {
                    "y": {"beginAtZero": True}
                }
            }
        )
    
    async def dashboard_certitude_distribution(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Distribution des scores de certitude.
        """
        # Buckets de certitude
        labels = ["0-25%", "25-50%", "50-75%", "75-100%"]
        
        # En production: requête DB avec agrégation
        distribution = await self._get_certitude_distribution(organization_id, days, db_client)
        
        return ChartData(
            chart_type="doughnut",
            title="Distribution des scores de certitude",
            labels=labels,
            datasets=[{
                "data": distribution,
                "backgroundColor": [
                    self.colors["error"],
                    self.colors["warning"],
                    self.colors["info"],
                    self.colors["success"],
                ],
            }],
            options={
                "plugins": {
                    "legend": {"position": "right"}
                }
            }
        )
    
    async def dashboard_topics_breakdown(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Répartition des sujets de conversation.
        """
        topics = await self._get_topics_breakdown(organization_id, days, db_client)
        
        return ChartData(
            chart_type="bar",
            title="Sujets les plus fréquents",
            labels=list(topics.keys()),
            datasets=[{
                "label": "Nombre de sessions",
                "data": list(topics.values()),
                "backgroundColor": self.colors["blues"],
            }],
            options={
                "indexAxis": "y",
                "scales": {"x": {"beginAtZero": True}}
            }
        )
    
    # =========================================================================
    # ANALYTICS DÉTAILLÉES
    # =========================================================================
    
    async def analytics_response_time(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Temps de réponse moyen par jour.
        """
        labels = []
        avg_times = []
        p95_times = []
        
        for i in range(days, 0, -1):
            date = datetime.utcnow() - timedelta(days=i)
            labels.append(date.strftime("%d/%m"))
            
            times = await self._get_response_times(organization_id, date, db_client)
            avg_times.append(times["avg"])
            p95_times.append(times["p95"])
        
        return ChartData(
            chart_type="line",
            title="Temps de réponse (ms)",
            labels=labels,
            datasets=[
                {
                    "label": "Moyenne",
                    "data": avg_times,
                    "borderColor": self.colors["primary"],
                    "tension": 0.4,
                },
                {
                    "label": "P95",
                    "data": p95_times,
                    "borderColor": self.colors["warning"],
                    "borderDash": [5, 5],
                    "tension": 0.4,
                }
            ]
        )
    
    async def analytics_decision_tree_usage(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Utilisation des branches de l'arbre de décision.
        """
        # Récupérer les paths utilisés
        paths = await self._get_decision_tree_usage(organization_id, days, db_client)
        
        # Compter les branches de premier niveau
        branch_counts = Counter()
        for path in paths:
            if len(path) > 1:
                branch_counts[path[1]] += 1  # Skip 'root'
        
        labels = list(branch_counts.keys())
        values = list(branch_counts.values())
        
        return ChartData(
            chart_type="pie",
            title="Utilisation de l'arbre de décision",
            labels=labels,
            datasets=[{
                "data": values,
                "backgroundColor": self.colors["mixed"],
            }]
        )
    
    async def analytics_sources_usage(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Documents les plus utilisés comme sources.
        """
        sources = await self._get_sources_usage(organization_id, days, db_client)
        
        # Top 10
        top_sources = dict(sorted(sources.items(), key=lambda x: x[1], reverse=True)[:10])
        
        return ChartData(
            chart_type="bar",
            title="Documents les plus cités",
            labels=list(top_sources.keys()),
            datasets=[{
                "label": "Citations",
                "data": list(top_sources.values()),
                "backgroundColor": self.colors["greens"],
            }],
            options={
                "indexAxis": "y"
            }
        )
    
    async def analytics_feedback_breakdown(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> ChartData:
        """
        Répartition des feedbacks.
        """
        feedback = await self._get_feedback_breakdown(organization_id, days, db_client)
        
        return ChartData(
            chart_type="doughnut",
            title="Feedbacks utilisateurs",
            labels=list(feedback.keys()),
            datasets=[{
                "data": list(feedback.values()),
                "backgroundColor": [
                    self.colors["success"],  # helpful
                    self.colors["warning"],  # not_helpful
                    self.colors["error"],    # incorrect
                    self.colors["info"],     # incomplete
                    self.colors["neutral"],  # escalate
                ],
            }]
        )
    
    # =========================================================================
    # KNOWLEDGE GRAPH VISUALIZATION
    # =========================================================================
    
    async def kg_network_graph(
        self,
        organization_id: str,
        db_client,
        max_nodes: int = 100
    ) -> dict:
        """
        Données pour visualisation réseau du Knowledge Graph.
        Compatible avec D3.js force-directed graph ou vis.js
        """
        nodes, edges = await self._get_kg_sample(organization_id, max_nodes, db_client)
        
        return {
            "nodes": [
                {
                    "id": n["id"],
                    "label": n.get("label", n.get("name", ""))[:30],
                    "group": n.get("type", "unknown"),
                    "size": n.get("importance", 10),
                    "color": self._get_node_color(n.get("type")),
                }
                for n in nodes
            ],
            "edges": [
                {
                    "from": e.get("source", e.get("from")),
                    "to": e.get("target", e.get("to")),
                    "label": e.get("type", ""),
                    "width": e.get("weight", 1),
                }
                for e in edges
            ],
            "options": {
                "physics": {
                    "stabilization": True,
                    "barnesHut": {
                        "gravitationalConstant": -2000,
                        "springLength": 100,
                    }
                }
            }
        }
    
    async def kg_hierarchy_tree(
        self,
        organization_id: str,
        db_client,
        root_type: str = "organization"
    ) -> dict:
        """
        Données pour visualisation hiérarchique.
        Compatible avec D3.js tree ou treemap.
        """
        hierarchy = await self._get_kg_hierarchy(organization_id, root_type, db_client)
        
        return {
            "name": "AGRICA",
            "children": hierarchy,
        }
    
    # =========================================================================
    # HEATMAP & TRENDS
    # =========================================================================
    
    async def heatmap_activity_by_hour(
        self,
        organization_id: str,
        db_client,
        weeks: int = 4
    ) -> dict:
        """
        Heatmap d'activité par jour/heure.
        """
        # Matrice 7 jours x 24 heures
        activity = await self._get_activity_heatmap(organization_id, weeks, db_client)
        
        return {
            "type": "heatmap",
            "title": "Activité par jour et heure",
            "xLabels": [f"{h}h" for h in range(24)],
            "yLabels": ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"],
            "data": activity,
            "colorScale": {
                "min": self.colors["blues"][4],  # Clair
                "max": self.colors["blues"][0],  # Foncé
            }
        }
    
    async def trends_certitude_improvement(
        self,
        organization_id: str,
        db_client,
        months: int = 6
    ) -> ChartData:
        """
        Tendance d'amélioration de la certitude sur plusieurs mois.
        """
        labels = []
        certitude_avg = []
        certitude_p25 = []
        certitude_p75 = []
        
        for i in range(months, 0, -1):
            date = datetime.utcnow() - timedelta(days=i*30)
            labels.append(date.strftime("%b %Y"))
            
            stats = await self._get_monthly_certitude_stats(organization_id, date, db_client)
            certitude_avg.append(stats["avg"])
            certitude_p25.append(stats["p25"])
            certitude_p75.append(stats["p75"])
        
        return ChartData(
            chart_type="line",
            title="Évolution de la certitude",
            labels=labels,
            datasets=[
                {
                    "label": "Moyenne",
                    "data": certitude_avg,
                    "borderColor": self.colors["primary"],
                    "fill": False,
                },
                {
                    "label": "P25",
                    "data": certitude_p25,
                    "borderColor": self.colors["warning"],
                    "borderDash": [5, 5],
                    "fill": False,
                },
                {
                    "label": "P75",
                    "data": certitude_p75,
                    "borderColor": self.colors["success"],
                    "borderDash": [5, 5],
                    "fill": False,
                }
            ]
        )
    
    # =========================================================================
    # EXPORT
    # =========================================================================
    
    def export_to_csv(self, chart_data: ChartData) -> str:
        """Exporte les données en CSV"""
        lines = []
        
        # Header
        header = ["Label"] + [ds.get("label", f"Serie{i}") for i, ds in enumerate(chart_data.datasets)]
        lines.append(",".join(header))
        
        # Data
        for i, label in enumerate(chart_data.labels):
            row = [label]
            for ds in chart_data.datasets:
                data = ds.get("data", [])
                row.append(str(data[i]) if i < len(data) else "")
            lines.append(",".join(row))
        
        return "\n".join(lines)
    
    def export_to_json(self, chart_data: ChartData) -> str:
        """Exporte les données en JSON"""
        return json.dumps(chart_data.to_chartjs(), indent=2, ensure_ascii=False)
    
    # =========================================================================
    # PRIVATE HELPERS (À implémenter avec vraie DB)
    # =========================================================================
    
    async def _get_org_stats(self, org_id: str, start_date: datetime, db_client) -> dict:
        """Récupère les stats d'une organisation"""
        # TODO: Implémenter avec vraie requête DB
        return {
            "total_sessions": 156,
            "sessions_change": 12,
            "avg_certitude": 0.73,
            "certitude_change": 0.05,
            "escalation_rate": 0.08,
            "escalation_change": -0.02,
            "satisfaction_rate": 0.85,
            "satisfaction_change": 0.03,
        }
    
    async def _get_sessions_count(self, org_id: str, date: datetime, db_client) -> int:
        # Simulé - en production: COUNT sur sessions
        import random
        return random.randint(5, 25)
    
    async def _get_escalations_count(self, org_id: str, date: datetime, db_client) -> int:
        import random
        return random.randint(0, 3)
    
    async def _get_certitude_distribution(self, org_id: str, days: int, db_client) -> list:
        # Simulé - en production: agrégation SQL
        return [8, 15, 35, 42]  # Distribution typique
    
    async def _get_topics_breakdown(self, org_id: str, days: int, db_client) -> dict:
        return {
            "Garanties santé": 45,
            "Cotisations": 32,
            "Sinistres": 28,
            "Adhésion": 18,
            "Documents": 12,
            "Prévoyance": 10,
        }
    
    async def _get_response_times(self, org_id: str, date: datetime, db_client) -> dict:
        import random
        return {
            "avg": random.randint(800, 1500),
            "p95": random.randint(2000, 4000),
        }
    
    async def _get_decision_tree_usage(self, org_id: str, days: int, db_client) -> list:
        # Simulé
        return [
            ["root", "garanties", "sante"],
            ["root", "cotisations"],
            ["root", "garanties", "prevoyance"],
            ["root", "sinistre", "arret_travail"],
        ] * 10
    
    async def _get_sources_usage(self, org_id: str, days: int, db_client) -> dict:
        return {
            "CCN52_Garanties": 45,
            "Notice_Information": 38,
            "Tableau_Garanties": 35,
            "Bareme_Cotisations": 28,
            "Conditions_Generales": 22,
        }
    
    async def _get_feedback_breakdown(self, org_id: str, days: int, db_client) -> dict:
        return {
            "Utile": 65,
            "Pas utile": 12,
            "Incorrect": 5,
            "Incomplet": 15,
            "Escalade": 3,
        }
    
    async def _get_kg_sample(self, org_id: str, max_nodes: int, db_client) -> tuple:
        # Simulé - en production: requête KG
        nodes = [
            {"id": "1", "label": "AGRICA", "type": "organization"},
            {"id": "2", "label": "Santé", "type": "coverage"},
            {"id": "3", "label": "Prévoyance", "type": "coverage"},
            {"id": "4", "label": "Garantie Hospi", "type": "guarantee"},
            {"id": "5", "label": "Garantie Optique", "type": "guarantee"},
        ]
        edges = [
            {"source": "1", "target": "2", "type": "offers"},
            {"source": "1", "target": "3", "type": "offers"},
            {"source": "2", "target": "4", "type": "includes"},
            {"source": "2", "target": "5", "type": "includes"},
        ]
        return nodes, edges
    
    async def _get_kg_hierarchy(self, org_id: str, root_type: str, db_client) -> list:
        return [
            {
                "name": "Santé",
                "children": [
                    {"name": "Hospitalisation", "value": 45},
                    {"name": "Optique", "value": 30},
                    {"name": "Dentaire", "value": 25},
                ]
            },
            {
                "name": "Prévoyance",
                "children": [
                    {"name": "Décès", "value": 35},
                    {"name": "Invalidité", "value": 40},
                    {"name": "Incapacité", "value": 25},
                ]
            }
        ]
    
    async def _get_activity_heatmap(self, org_id: str, weeks: int, db_client) -> list:
        # Matrice 7x24 simulée
        import random
        return [[random.randint(0, 20) for _ in range(24)] for _ in range(7)]
    
    async def _get_monthly_certitude_stats(self, org_id: str, date: datetime, db_client) -> dict:
        import random
        base = 0.65 + random.random() * 0.1
        return {
            "avg": base,
            "p25": base - 0.15,
            "p75": base + 0.12,
        }
    
    def _get_node_color(self, node_type: str) -> str:
        type_colors = {
            "organization": self.colors["primary"],
            "product": self.colors["secondary"],
            "coverage": self.colors["accent"],
            "guarantee": self.colors["success"],
            "exclusion": self.colors["error"],
            "document": self.colors["info"],
        }
        return type_colors.get(node_type, self.colors["neutral"])


# =============================================================================
# SINGLETON
# =============================================================================

dataviz_service = DataVizService()
