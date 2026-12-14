"""Mejora 1 (Proyecto asignado: Data Warehouse de agua CDMX).

Implementa el detector robusto basado en puntaje z modificado (mediana y MAD,
Iglewicz & Hoaglin, 1993) sobre escala logarítmica:

    M_g = 0.6745 * |log(x_g) - mediana_alcaldia| / (MAD_alcaldia + eps)

y lo compara contra el detector original desplegado (A_g, media y desviación
estándar en escala lineal) y el detector log-A_g del manuscrito v3 (secciones
5.4, 5.5 y 5.6) bajo dos generadores sintéticos (log-normal y colas pesadas
Student-t) con 20 semillas, replicando la estructura de 1,553 colonias en 16
alcaldías y 47 anomalías inyectadas (3% de prevalencia).

Uso:
    python3 mejora1_detector_robusto.py
    python3 mejora1_detector_robusto.py --csv export_colonias.csv
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

EPS = 1e-9
CONST_MAD = 0.6745
N_COLONIAS = 1553
N_ALCALDIAS = 16
N_SEEDS = 20
N_ANOMALIAS = 47  # ~3% de 1,553 (Sección 5.4 del manuscrito)


def score_ag_lineal(df: pd.DataFrame) -> np.ndarray:
    """Detector original desplegado: A_g = |(x_g - mu) / (sigma + eps)| por alcaldía."""
    scores = np.zeros(len(df), dtype=float)
    for _, idx in df.groupby("alcaldia").groups.items():
        vals = df.loc[idx, "consumo"].to_numpy(dtype=float)
        mu = vals.mean()
        sigma = vals.std(ddof=0)
        scores[idx] = np.abs((vals - mu) / (sigma + EPS))
    return scores


def score_log_ag(df: pd.DataFrame) -> np.ndarray:
    """Detector log-A_g (Sección 5.5): A_g aplicado a log(x_g) por alcaldía."""
    scores = np.zeros(len(df), dtype=float)
    for _, idx in df.groupby("alcaldia").groups.items():
        vals = np.log(np.maximum(df.loc[idx, "consumo"].to_numpy(dtype=float), EPS))
        mu = vals.mean()
        sigma = vals.std(ddof=0)
        scores[idx] = np.abs((vals - mu) / (sigma + EPS))
    return scores


def score_mg_robusto(df: pd.DataFrame) -> np.ndarray:
    """Mejora 1: puntaje z modificado M_g = 0.6745 * |y - med| / (MAD + eps) en log(x_g)."""
    scores = np.zeros(len(df), dtype=float)
    for _, idx in df.groupby("alcaldia").groups.items():
        vals = np.log(np.maximum(df.loc[idx, "consumo"].to_numpy(dtype=float), EPS))
        med = np.median(vals)
        mad = np.median(np.abs(vals - med))
        scores[idx] = CONST_MAD * np.abs(vals - med) / (mad + EPS)
    return scores


def average_precision(y_true: np.ndarray, scores: np.ndarray) -> float:
    """AP no interpolada (equivalente a PR-AUC en la Sección 5.4)."""
    order = np.argsort(-scores)
    y_sorted = y_true[order]
    n_pos = y_sorted.sum()
    if n_pos == 0:
        return 0.0
    tp = np.cumsum(y_sorted)
    ranks = np.arange(1, len(y_sorted) + 1)
    precisions = tp / ranks
    return float((precisions * y_sorted).sum() / n_pos)


def generar_datos_sinteticos(rng: np.random.Generator, tipo: str, prop_picos: float):
    """Genera 1,553 colonias en 16 alcaldías e inyecta 47 anomalías (picos y caídas)."""
    # Tamaños de alcaldía aproximados sumando 1,553
    alcaldias = rng.integers(0, N_ALCALDIAS, size=N_COLONIAS)
    medias_alc = rng.uniform(9.5, 11.5, size=N_ALCALDIAS)

    if tipo == "lognormal":
        # Generador base del manuscrito (log-normal)
        log_x = medias_alc[alcaldias] + rng.normal(0.0, 0.85, size=N_COLONIAS)
    elif tipo == "colas_pesadas":
        # Generador alternativo con colas pesadas (Student-t df=3)
        log_x = medias_alc[alcaldias] + rng.standard_t(df=3, size=N_COLONIAS) * 0.65
    else:
        raise ValueError(f"Generador desconocido: {tipo}")

    consumo = np.exp(log_x)
    idx_anom = rng.choice(N_COLONIAS, size=N_ANOMALIAS, replace=False)
    n_picos = int(round(N_ANOMALIAS * prop_picos))
    idx_picos = idx_anom[:n_picos]
    idx_caidas = idx_anom[n_picos:]

    # Perturbación fuerte del manuscrito (Sección 5.5): picos x3-6, caídas x0.05-0.25
    consumo[idx_picos] *= rng.uniform(3.0, 6.0, size=len(idx_picos))
    consumo[idx_caidas] *= rng.uniform(0.05, 0.25, size=len(idx_caidas))

    etiqueta = np.zeros(N_COLONIAS, dtype=int)
    etiqueta[idx_picos] = 1   # pico
    etiqueta[idx_caidas] = 2  # caída

    df = pd.DataFrame({"alcaldia": alcaldias, "consumo": consumo})
    return df, etiqueta


def evaluar_escenario(tipo: str, prop_picos: float, nombre: str):
    metodos = {
        "A_g (original)": score_ag_lineal,
        "log-A_g (manuscrito)": score_log_ag,
        "M_g (Mejora 1: Mediana+MAD)": score_mg_robusto,
    }
    acum = {m: {"f1": [], "ap": [], "rec_picos": [], "rec_caidas": []} for m in metodos}

    for seed in range(N_SEEDS):
        rng = np.random.default_rng(1000 + seed)
        df, etiqueta = generar_datos_sinteticos(rng, tipo, prop_picos)
        y_bin = (etiqueta > 0).astype(int)
        mask_picos = etiqueta == 1
        mask_caidas = etiqueta == 2

        for m_name, fn in metodos.items():
            scores = fn(df)
            # Punto operativo igualado: emitir exactamente N_ANOMALIAS alertas
            top_k = np.argsort(-scores)[:N_ANOMALIAS]
            pred = np.zeros(len(df), dtype=int)
            pred[top_k] = 1

            f1 = float((pred & y_bin).sum() / N_ANOMALIAS)
            ap = average_precision(y_bin, scores)
            rec_p = float((pred[mask_picos]).mean()) if mask_picos.any() else 0.0
            rec_c = float((pred[mask_caidas]).mean()) if mask_caidas.any() else 0.0

            acum[m_name]["f1"].append(f1)
            acum[m_name]["ap"].append(ap)
            acum[m_name]["rec_picos"].append(rec_p)
            acum[m_name]["rec_caidas"].append(rec_c)

    filas = []
    for m_name, d in acum.items():
        filas.append({
            "escenario": nombre,
            "metodo": m_name,
            "P=R=F1": np.mean(d["f1"]),
            "F1_std": np.std(d["f1"]),
            "AP": np.mean(d["ap"]),
            "Rec_picos": np.mean(d["rec_picos"]),
            "Rec_caidas": np.mean(d["rec_caidas"]),
        })
    return pd.DataFrame(filas)


def analizar_datos_reales(csv_path: Path):
    """Compara cuántas de las top-15 colonias quedan bajo la mediana con A_g vs M_g."""
    df = pd.read_csv(csv_path)
    df = df.rename(columns={c: c.strip().lower() for c in df.columns})
    if "consumo" not in df.columns:
        for cand in ["consumo_total", "total_agua", "volumen"]:
            if cand in df.columns:
                df["consumo"] = df[cand]
                break
    df = df[df["consumo"] > 0].reset_index(drop=True)
    med_alc = df.groupby("alcaldia")["consumo"].transform("median")

    print("\n=== Evaluación sobre datos reales:", csv_path.name, "===")
    for nombre, fn in [("A_g (original)", score_ag_lineal), ("M_g (Mejora 1)", score_mg_robusto)]:
        df["score"] = fn(df)
        top15 = df.nlargest(15, "score")
        bajo_med = int((top15["consumo"] < med_alc.loc[top15.index]).sum())
        sobre_med = 15 - bajo_med
        print(f"  {nombre:18s} -> Top 15: {sobre_med} sobre mediana, {bajo_med} bajo mediana (déficit)")


def graficar(resultados: pd.DataFrame, salida_png: Path):
    escenarios = resultados["escenario"].unique()
    fig, axes = plt.subplots(1, len(escenarios), figsize=(14, 4.8), sharey=True)
    colores = ["#d9534f", "#f0ad4e", "#2e7d32"]

    for ax, esc in zip(axes, escenarios):
        sub = resultados[resultados["escenario"] == esc]
        x = np.arange(3)
        w = 0.25
        for i, (_, row) in enumerate(sub.iterrows()):
            vals = [row["P=R=F1"], row["Rec_picos"], row["Rec_caidas"]]
            bars = ax.bar(x + (i - 1) * w, vals, width=w, label=row["metodo"], color=colores[i])
            for b in bars:
                h = b.get_height()
                ax.text(b.get_x() + b.get_width() / 2, h + 0.02, f"{h:.2f}",
                        ha="center", va="bottom", fontsize=7.5)
        ax.set_title(esc, fontsize=10, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(["P=R=F1", "Rec. Picos", "Rec. Caídas"], fontsize=9)
        ax.set_ylim(0, 1.12)
        ax.grid(axis="y", linestyle="--", alpha=0.4)

    axes[0].set_ylabel("Desempeño (media de 20 semillas)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=9)
    fig.suptitle("Mejora 1: Detector original (A_g) vs. log-A_g vs. Puntaje Z Modificado (M_g)",
                 fontsize=12, fontweight="bold")
    plt.tight_layout(rect=[0, 0.08, 1, 0.93])
    fig.savefig(salida_png, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Benchmark de Mejora 1 (puntaje z modificado M_g).")
    parser.add_argument("--csv", type=Path, default=None,
                        help="CSV opcional exportado de PostgreSQL con columnas alcaldia,colonia,consumo")
    parser.add_argument("--out-png", type=Path, default=Path("mejora1_resultados.png"),
                        help="Ruta de la gráfica comparativa")
    args = parser.parse_args()

    escenarios = [
        ("lognormal", 0.70, "Log-normal (70% picos / 30% caídas)"),
        ("lognormal", 0.10, "Log-normal (10% picos / 90% caídas)"),
        ("colas_pesadas", 0.70, "Colas pesadas t(df=3) (70% picos / 30% caídas)"),
    ]

    tablas = [evaluar_escenario(t, p, n) for t, p, n in escenarios]
    res = pd.concat(tablas, ignore_index=True)

    pd.set_option("display.max_columns", 10)
    pd.set_option("display.width", 120)
    print("=== RESULTADOS BENCHMARK MEJORA 1 (20 semillas, 1,553 colonias, 47 anomalías) ===")
    print(res.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    graficar(res, args.out_png)
    print(f"\nGráfica guardada en: {args.out_png}")

    if args.csv and args.csv.exists():
        analizar_datos_reales(args.csv)


if __name__ == "__main__":
    main()
