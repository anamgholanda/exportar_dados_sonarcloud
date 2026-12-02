import base64
import csv
import json
import os
from itertools import groupby
from typing import Iterator
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://sonarcloud.io/api"
PROJECTS = [
    "anamgholanda_bloc",
    "anamgholanda_fl_chart",
    "anamgholanda_flutterfire",
    "anamgholanda_getwidget",
    "anamgholanda_riverpod",
    "anamgholanda_samples",
]

TOKEN = os.environ.get("SONAR_TOKEN")
if not TOKEN:
    print("Defina a variável de ambiente SONAR_TOKEN")
    exit(1)
AUTH = "Basic " + base64.b64encode(f"{TOKEN}:".encode()).decode()


def http_get(endpoint: str, **params):
    url = f"{BASE_URL}{endpoint}?{urlencode(params)}"
    req = Request(url, headers={"Authorization": AUTH})
    with urlopen(req) as res:
        return json.load(res)


def salvar_csv(filename: str, fieldnames: list[str], rows: list):
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


METRICS = [
    "ncloc",
    "duplicated_lines_density",
    "software_quality_reliability_issues",
    "software_quality_security_issues",
    "software_quality_maintainability_issues",
    "reliability_rating",
    "security_rating",
    "sqale_rating",
]


#1: Coleta métricas, por projeto, via API e exporta dados em arquivo CSV
def exportar_metricas():
    rows = []
    for project in PROJECTS:
        row = {"project": project}
        try:
            data = http_get("/measures/component", component=project, metricKeys=",".join(METRICS))
            for metrica in data["component"].get("measures", []):
                row[metrica["metric"]] = metrica.get("value")
        except HTTPError as e:
            print(f"Erro em projeto ${project}")
            raise e
        rows.append(row)
    salvar_csv("metricas.csv", ["project"] + METRICS, rows)


ORGANIZATION = "anamgholanda"
STATUSES = "OPEN,REOPENED"
ISSUE_FIELDS = [
    "key",
    "rule",
    "severity",
    "type",
    "status",
    "component",
    "line",
    "message",
    "effort",
    "creationDate",
]
MAX_PAGE_SIZE = 500
MAX_TOTAL_SIZE = 10000


#2: Coleta todas as issues de todos os projetos em uma lista
def obter_issues() -> list[dict]:
    all_issues = []
    for project in PROJECTS:
        project_issues = []
        page = 1
        try:
            while True:
                data = http_get(
                    "/issues/search",
                    componentKeys=project,
                    organization=ORGANIZATION,
                    statuses=STATUSES,
                    ps=MAX_PAGE_SIZE,
                    p=page,
                )
                project_issues.extend(data["issues"])
                if page * MAX_PAGE_SIZE >= min(data["paging"]["total"], MAX_TOTAL_SIZE):
                    break
                page += 1
            print(f"{project}: {len(project_issues)} issues")
        except HTTPError as e:
            print(f"Erro em projeto ${project}")
            raise e

        for issue in project_issues:
            all_issues.extend(
                [
                    {
                        "rule": issue["rule"],
                        "message": issue["message"],
                        "project": issue["project"],
                        "quality": impact["softwareQuality"],
                        "severity": impact["severity"],
                        "effort": issue["effort"],
                    }
                    for impact in issue["impacts"]
                ]
            )
    
    return all_issues


SOFTWARE_QUALITIES = ["RELIABILITY", "MAINTAINABILITY", "SECURITY"]
IMPACT_SEVERITIES = ["BLOCKER", "HIGH", "MEDIUM", "LOW", "INFO"]


def project_index(issue: dict):
    return PROJECTS.index(issue["project"])


def severity_index(issue: dict):
    return IMPACT_SEVERITIES.index(issue["severity"])


#3: Exporta um arquivo CSV com a quantidade de issues de uma qualidade, por projeto, linguagem e severidade
def exportar_quantidades_issues(issues: list[dict], qualidade: str):
    issues_por_tipo = filter(
        lambda issue: issue["quality"] == qualidade,
        issues,
    )
    issues_ordenados = sorted(
        issues_por_tipo,
        key=lambda issue: (project_index(issue), severity_index(issue), issue["rule"]),
    )
    grupos_severidade = groupby(
        issues_ordenados,
        key=lambda issue: (
            issue["project"],
            issue["severity"],
            "dart" if issue["rule"].startswith("dart:") else "other",
        ),
    )
    rows = [
        {
            "project": project,
            "language": language,
            "severity": severity,
            "quantity": len(list(issues)),
        }
        for (project, severity, language), issues in grupos_severidade
    ]
    salvar_csv(f"grupos_{qualidade}.csv", ["project", "language", "severity", "quantity"], rows)


def resumir_issues(issues: list[dict]):
    issue = issues[0]
    return {
        "message": issue["message"],
        "quantity": len(issues),
        "projects": ",".join(set([issue["project"] for issue in issues])),
        "severity": issue["severity"],
        "effort": issue["effort"],
    }


#4: Exporta um arquivo CSV detalhando as regras de uma qualidade infringidas em todos os projetos
def exportar_regras_issues(issues: list[dict], qualidade: str):
    issues_por_tipo = filter(lambda issue: issue["quality"] == qualidade, issues)
    issues_ordenados = sorted(issues_por_tipo, key=lambda issue: issue["rule"])
    grupos_regra = map(
        lambda grupo: (grupo[0], resumir_issues(list(grupo[1]))),
        groupby(issues_ordenados, key=lambda issue: issue["rule"]),
    )
    grupos_regra_ordenados = sorted(grupos_regra, key=lambda group: -group[1]["quantity"])
    rows = [{"rule": rule, **issue} for rule, issue in grupos_regra_ordenados]
    salvar_csv(
        f"regras_{qualidade}.csv",
        ["rule", "message", "quantity", "projects", "severity", "effort"],
        rows,
    )


if __name__ == "__main__":
    try:
        exportar_metricas()
        issues = obter_issues()
        for quality in SOFTWARE_QUALITIES:
            exportar_quantidades_issues(issues, quality)
            exportar_regras_issues(issues, quality)
    except HTTPError as e:
        print(e)

    print("Exportação concluída")
