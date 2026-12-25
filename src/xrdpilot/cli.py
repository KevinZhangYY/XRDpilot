from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys
from . import __version__, workflow
from .figures import LABEL, summarize


def main():
    parser = ArgumentParser(
        prog="xrdpilot", description="Local powder diffraction workbench"
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("ui")
    bench = sub.add_parser(
        "compare", help="Compare paired cloud and fixed runs with identical budgets"
    )
    bench.add_argument("cloud", type=Path)
    bench.add_argument("fixed", type=Path)
    summary = sub.add_parser("summarize")
    summary.add_argument("root", type=Path)
    login = sub.add_parser(
        "login", help="Sign in to your own Codex account for XRDpilot"
    )
    auth = login.add_mutually_exclusive_group()
    auth.add_argument("--status", action="store_true")
    auth.add_argument("--device-auth", action="store_true")
    sub.add_parser("logout", help="Sign out of XRDpilot's private Codex profile")
    sub.add_parser(
        "init", help="Create pilot.local.toml in this directory without overwriting it"
    )
    r = ArgumentParser(add_help=False)
    r.add_argument("raw", type=Path)
    r.add_argument("--cif", nargs="+", required=True, type=Path)
    r.add_argument("--engine", choices=[*LABEL, "both"], default="both")
    r.add_argument("--wavelength", type=float, default=1.5406)
    r.add_argument("--coeffs", type=int, default=12)
    r.add_argument("--config", default="pilot.local.toml")
    r.add_argument("--out", type=Path, default=workflow.project())
    manual = sub.add_parser(
        "refine", parents=[r], help="Use only the specified settings"
    )
    manual.add_argument(
        "--profile",
        choices=[
            "fixed",
            "standard",
            "width",
            "strain",
            "shape",
            "gaussian",
            "resolution",
            "instrument_width",
            "lorentz",
            "size_width",
            "caglioti",
        ],
        default="standard",
    )
    for key in ("zero", "cell"):
        manual.add_argument("--freeze-" + key, action="store_false", dest=key)
    for key in ("oxygen", "texture", "doublet", "angular", "linear", "axial"):
        manual.add_argument("--" + key, action="store_true")
    agent = sub.add_parser(
        "agent", parents=[r], help="Compare verified trials with optional AI planning"
    )
    agent.add_argument("--candidates", nargs="+", type=Path, default=[])
    agent.add_argument(
        "--budget", "--rounds", type=int, default=5, choices=range(1, 21)
    )
    agent.add_argument("--patience", type=int, choices=range(1, 21), default=4)
    agent.add_argument(
        "--seed",
        type=Path,
        help="Reproduce an existing engine result as the initial fit",
    )
    agent.add_argument("--max-candidates", type=int, default=3, choices=range(13))
    agent.add_argument(
        "--split-tail",
        action="store_true",
        help="FullProf only: compare cell, orientation and width for a previously frozen final phase",
    )
    agent.add_argument("--instrument-tests", action="store_true")
    agent.add_argument(
        "--exact",
        action="store_true",
        help="Use the complete trial budget with no early stop for matched comparisons",
    )
    agent.add_argument(
        "--provider",
        choices=["local", "fixed", "codex", "api"],
        default="local",
        help="codex/remote api send relative summaries each round, fixed runs matched controls, local runs legacy rules without an LLM",
    )
    agent.add_argument(
        "--api-base",
        help="Base URL including /v1; set XRDPILOT_API_KEY for authentication",
    )
    agent.add_argument("--model", default="")
    agent.add_argument("--instruction", default="")
    args = parser.parse_args()
    if args.op == "init":
        target = Path("pilot.local.toml")
        try:
            with target.open("xb") as f:
                f.write(Path(__file__).with_name("pilot.example.toml").read_bytes())
        except FileExistsError:
            print(f"已保留现有配置 {target.resolve()}")
            return
        print(f"请在 {target.resolve()} 配置至少一个精修内核，然后运行 xrdpilot ui。")
        return
    if args.op in {"login", "logout"}:
        from . import codex_cli

        try:
            if args.op == "logout":
                codex_cli.logout()
                print("已退出 XRDpilot 的个人 Codex 账号。")
                return
            if not args.status:
                if codex_cli.login(device=args.device_auth):
                    parser.error("登录未完成，请重试。")
            ready = codex_cli.logged_in()
            print(
                "XRDpilot · Codex CLI 已登录"
                if ready
                else "XRDpilot · 未登录，请运行 xrdpilot login"
            )
            return 0 if ready else 1
        except RuntimeError as exc:
            parser.error(str(exc))
    if args.op == "ui":
        return subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(Path(__file__).with_name("ui.py")),
                "--server.address=127.0.0.1",
                "--browser.gatherUsageStats=false",
                "--server.showEmailPrompt=false",
            ]
        )
    if args.op == "compare":
        from .benchmark import compare

        rows = compare(args.cloud, args.fixed)
        print(f"{len(rows)} pairs · {args.cloud/'benchmark.pdf'}")
        return
    if args.op == "summarize":
        summarize(args.root)
        return
    if args.op == "agent":
        provider = None
        if args.provider == "api" and not (args.api_base and args.model):
            parser.error("API requires --api-base and --model")
        if args.provider in ("codex", "api"):
            if args.provider == "codex" and args.api_base:
                parser.error("--api-base requires --provider api")
            provider = dict(
                kind=args.provider,
                base=args.api_base,
                model=args.model,
                instruction=args.instruction,
            )
        elif args.instruction or args.model or args.api_base:
            parser.error("Select --provider codex or api to use a language model")
        if args.provider == "fixed":
            provider = {"kind": "fixed"}
        if args.split_tail and (
            not provider or not args.seed or args.engine != "fullprof"
        ):
            parser.error(
                "--split-tail requires a FullProf seed and fixed or cloud provider"
            )
        if provider and args.instrument_tests:
            parser.error("Feedback holds instrument assumptions fixed")
        if not provider and (args.seed or args.budget > 7 or args.exact):
            parser.error(
                "Seeded or matched feedback requires --provider codex, api or fixed"
            )
        kwargs = dict(
            candidates=args.candidates,
            agent_settings=dict(
                provider=provider,
                budget=args.budget,
                max_candidates=args.max_candidates,
                **(
                    dict(
                        patience=args.patience,
                        seed=args.seed,
                        split_tail=args.split_tail,
                        exact=args.exact or args.provider == "fixed",
                    )
                    if provider
                    else dict(instrument=args.instrument_tests)
                ),
            ),
        )
    else:
        kwargs = dict(
            options=dict(
                profile=args.profile,
                zero=args.zero,
                cell=args.cell,
                oxygen=args.oxygen,
                linear=args.linear,
                axial=args.axial,
                texture=args.texture,
                doublet=args.doublet,
                geometry="angular" if args.angular else "standard",
            )
        )
    try:
        done, errors = workflow.refine(
            args.out,
            args.raw,
            args.cif,
            list(LABEL) if args.engine == "both" else [args.engine],
            args.wavelength,
            args.coeffs,
            args.config,
            **kwargs,
        )
    except (RuntimeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    for result in done:
        if args.op == "agent":
            import json

            audit = json.loads((args.out / result["engine"] / "audit.json").read_text())
            print(
                f"Baseline Rwp={audit['baseline']:.3f}% → {audit['selected']} ({audit['provider']}) {audit.get('stop','')}"
            )
        print(
            f"{result['engine']} Rwp={result['Rwp']:.3f}% Rp={result['Rp']:.3f}% converged={result['converged']}"
        )
    print(args.out.resolve())
    if errors:
        sys.exit(str(errors))


if __name__ == "__main__":
    sys.exit(main())
