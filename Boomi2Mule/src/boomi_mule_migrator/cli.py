"""
CLI entrypoint: boomi-mule analyze | migrate deterministic | migrate full
All migration steps are deterministic (no LLM).
"""

import json
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.tree import Tree

from boomi_mule_migrator.boomi.parser import parse_boomi_export
from boomi_mule_migrator.rules.mapping_engine import MappingEngine
from boomi_mule_migrator.mule.generator import MuleGenerator
from boomi_mule_migrator.ai.orchestrator import Orchestrator

console = Console()


def _load_config(config_path: str | Path | None) -> dict:
    if config_path and Path(config_path).exists():
        with open(config_path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    for candidate in [
        Path.cwd() / "configs" / "settings.yaml",
        Path(__file__).resolve().parent.parent.parent / "configs" / "settings.yaml",
    ]:
        if candidate.exists():
            with open(candidate, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


@click.group()
@click.option("--config", "-c", type=click.Path(exists=True), help="Path to settings.yaml")
@click.pass_context
def cli(ctx, config):
    """Boomi to MuleSoft 4.0 Migration Tool (100% deterministic)."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config
    ctx.obj["config"] = _load_config(config)


@cli.command()
@click.argument("input_path", type=click.Path(exists=True))
@click.option("--out", "-o", "out_dir", type=click.Path(), default="analysis", help="Output directory")
@click.pass_context
def analyze(ctx, input_path, out_dir):
    """Analyze Boomi export (ZIP/XML/JSON) and produce IR + report.

    Writes process_*.json (IR) and report.json into OUT. That folder is then
    used as input for: boomi-mule migrate deterministic OUT --out mule_out/
    """
    console.print(f"[bold]Analyzing[/bold] {input_path} -> {out_dir}")
    processes = parse_boomi_export(input_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for i, proc in enumerate(processes):
        ir_path = out / f"process_{i}_{proc.name or proc.id}.json"
        ir_path.write_text(proc.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"  [green]IR[/green] {ir_path}")
    report = {
        "process_count": len(processes),
        "processes": [{"id": p.id, "name": p.name} for p in processes],
    }
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    console.print(f"[green]Done.[/green] {len(processes)} process(es), report in {out_dir}")


@cli.group()
def migrate():
    """Run migration (100% deterministic pipeline)."""
    pass


@migrate.command("deterministic")
@click.argument(
    "analysis_dir",
    type=click.Path(exists=True),
    metavar="ANALYSIS_DIR",
)
@click.option("--out", "-o", "out_dir", type=click.Path(), default="mule_partial", help="Output directory")
@click.option("--rules", "-r", type=click.Path(exists=True), help="mapping_rules.yaml path")
@click.option("--no-docs", is_flag=True, help="Skip generating migration-notes.md")
@click.pass_context
def migrate_deterministic(ctx, analysis_dir, out_dir, rules, no_docs):
    """Run deterministic migration from IR (no XML here).

    Input is ANALYSIS_DIR: a folder containing process_*.json files produced by
    'boomi-mule analyze <boomi_export.zip|xml|json> --out ANALYSIS_DIR'.
    Reads those JSON (IR) files and generates the Mule 4 project.
    """
    from boomi_mule_migrator.ir.model import IRProcess

    console.print(f"[bold]Deterministic migration[/bold] {analysis_dir} -> {out_dir}")
    root = Path(__file__).resolve().parent.parent.parent
    rules_path = Path(rules) if rules else root / "configs" / "mapping_rules.yaml"
    if not rules_path.exists():
        console.print("[yellow]mapping_rules.yaml not found; using defaults.[/yellow]")
        rules_path = None
    engine = MappingEngine(rules_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    analysis_path = Path(analysis_dir)
    json_files = list(analysis_path.glob("process_*.json"))
    if not json_files:
        console.print(
            "[yellow]No process_*.json found in analysis dir.[/yellow]\n"
            "Run first: boomi-mule analyze <your_boomi.zip|xml|json> --out analysis/"
        )
        return
    for jf in json_files:
        proc = IRProcess.model_validate_json(jf.read_text(encoding="utf-8"))
        result = engine.apply(proc)
        gen = MuleGenerator()
        generated = gen.generate(proc, result, out, include_docs=not no_docs)
        for g in generated:
            console.print(f"  [green]Generated[/green] {g}")
    console.print("[green]Done.[/green]")


@migrate.command("full")
@click.argument(
    "input_path",
    type=click.Path(exists=True),
    metavar="BOOMI_INPUT",
)
@click.option("--out", "-o", "out_dir", type=click.Path(), default="complete_project", help="Target directory for Mule 4 project")
@click.option("--no-docs", is_flag=True, help="Skip generating migration-notes.md")
@click.option("--no-validate", is_flag=True, help="Skip validation step")
@click.option(
    "--fix-xml/--no-fix-xml",
    default=True,
    help="If validation fails, run deterministic XML fixer once and re-validate",
)
@click.option("--save-analysis", is_flag=True, help="Save IR as JSON in output/analysis (for debugging; not needed for migration)")
@click.option("--standalone", is_flag=True, help="Per-process output subdirs (no single POM/global config)")
@click.pass_context
def migrate_full(ctx, input_path, out_dir, no_docs, no_validate, fix_xml, save_analysis, standalone):
    """ZIP or folder of Boomi XML -> Mule 4 project (no JSON in your flow).

    BOOMI_INPUT: path to a .zip (Boomi export) or a folder that contains
    Boomi process .xml files. Output is a single Mule 4 project under --out
    with pom.xml, global config, flows, and config.yaml. Use --standalone
    to get one subdir per process instead.
    """
    config = ctx.obj["config"]
    config.setdefault("output", {})["include_docs"] = not no_docs
    console.print(f"[bold]Boomi -> Mule 4[/bold]  Input: {input_path}  Output: {out_dir}")
    processes = parse_boomi_export(input_path)
    if not processes:
        console.print("[red]No Boomi processes found. Ensure input is a .zip or folder containing process .xml files.[/red]")
        return
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if save_analysis:
        analysis_dir = out / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        for i, proc in enumerate(processes):
            (analysis_dir / f"process_{i}_{proc.name or proc.id}.json").write_text(
                proc.model_dump_json(indent=2), encoding="utf-8"
            )
    root = Path(__file__).resolve().parent.parent.parent
    rules_path = root / "configs" / "mapping_rules.yaml"
    if not rules_path.exists():
        rules_path = None
    engine = MappingEngine(rules_path)
    gen = MuleGenerator(
        base_path=config.get("output", {}).get("base_path", "src/main/mule"),
        resources_path=config.get("output", {}).get("resources_path", "src/main/resources"),
    )

    if standalone:
        orch = Orchestrator(config=config, rules_path=rules_path)
        for i, proc in enumerate(processes):
            console.print(f"  Migrating [cyan]{proc.name or proc.id}[/cyan]...")
            result = orch.run_full(
                proc,
                out / (proc.name or f"process_{i}").replace(" ", "-"),
                include_docs=not no_docs,
                run_validation=not no_validate,
                fix_xml=fix_xml,
            )
            tree = Tree("Result")
            tree.add(f"Files: {len(result.get('generated_files', []))}")
            if result.get("validation"):
                v = result["validation"]
                tree.add(f"Validation: {'passed' if v.get('passed') else 'failed'}")
            console.print(tree)
    else:
        from boomi_mule_migrator.project_analyzer import analyze_project, config_yaml_from_analysis
        from boomi_mule_migrator.mule.pom_generator import write_pom
        from boomi_mule_migrator.mule.global_config_generator import write_global_config

        analysis = analyze_project(processes)
        project_name = (out.name or "mule4-migrated").replace(" ", "-")
        pom_path = write_pom(processes, out, project_name=project_name)
        console.print(f"  [green]POM[/green] {pom_path}")
        mule_dir = out / gen.base_path
        mule_dir.mkdir(parents=True, exist_ok=True)
        res_dir = out / gen.resources_path
        res_dir.mkdir(parents=True, exist_ok=True)
        global_cfg = write_global_config(processes, mule_dir, filename="global-config.xml")
        if global_cfg:
            console.print(f"  [green]Global config[/green] {global_cfg}")
        config_yaml = config_yaml_from_analysis(analysis)
        (res_dir / "config.yaml").write_text(config_yaml, encoding="utf-8")
        console.print(f"  [green]Config[/green] {res_dir / 'config.yaml'}")

        for i, proc in enumerate(processes):
            console.print(f"  Migrating [cyan]{proc.name or proc.id}[/cyan]...")
            rule_result = engine.apply(proc)
            generated = gen.generate(
                proc,
                rule_result,
                out,
                include_docs=not no_docs,
                write_config=False,
            )
            for g in generated:
                console.print(f"    [dim]{g.relative_to(out)}[/dim]")
        if not no_validate:
            from boomi_mule_migrator.mule.validator import validate_project_dir
            from boomi_mule_migrator.mule.xml_fixer import fix_flow_xml_files_in_project

            v = validate_project_dir(out)
            if not v.get("passed") and fix_xml:
                fx = fix_flow_xml_files_in_project(out)
                if fx.get("files_updated"):
                    console.print(f"  [yellow]XML fixer updated {fx['files_updated']} flow file(s)[/yellow]")
                v = validate_project_dir(out)
            console.print(f"  Validation: {'passed' if v.get('passed') else 'failed'} [dim]{v}[/dim]")
    console.print("[green]Full migration done.[/green]")


def main():
    cli(obj={})


if __name__ == "__main__":
    main()
