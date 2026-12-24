"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CheckCircle2, Eye, Loader2, Search, ShieldCheck, XCircle } from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { ExportLink } from "@/components/ui/ExportLink";
import { Dialog } from "@/components/ui/overlays";
import {
  Button,
  EmptyState,
  ErrorState,
  KeyValue,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  RatioBar,
  SegmentedControl,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { ApiClientError, apiClient } from "@/lib/api-client";
import { modifiedExpenditureMinor } from "@/lib/decision-expenditure";
import { formatDecimal, formatInt, formatIsoDateTimeFr, formatMinor, shortHash } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { PRIORITY_LABELS, approvalStatus, roleLabel, siteLabel, solverStatus } from "@/lib/labels";
import { DUR, EASE, gsap, prefersReducedMotion } from "@/lib/motion";
import type { DecisionAuditItem, DecisionDetailResponse } from "@/lib/types";

type StatusFilter = "" | "pending_human_approval" | "approved" | "rejected" | "modified";
type Action = "approve" | "reject" | "modify";

export default function DecisionsPage() {
  const router = useRouter();
  const { session } = useSession();
  const canApprove = Boolean(session?.roles.some((r) => r === "approver" || r === "admin"));
  const [status, setStatus] = useState<StatusFilter>("");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [action, setAction] = useState<Action | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "success" | "info"; text: string } | null>(null);
  const [actionError, setActionError] = useState<{ status?: number; message: string } | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const qId = new URLSearchParams(window.location.search).get("id");
    if (qId) setSelectedId(qId);
  }, []);

  const list = useApi((s) => apiClient.listDecisions({ status: status || undefined, limit: 50 }, s), [status], !!session);
  const kpis = useApi((s) => apiClient.getDecisionKpis(s), [], !!session);
  const activeId = selectedId || list.data?.items[0]?.decision_id || "";
  const detail = useApi(
    async (s) => {
      const d = await apiClient.getDecision(activeId, s);
      const [a, m] = await Promise.all([
        apiClient.getDecisionAudit(activeId, s),
        d.approval_status === "modified" ? apiClient.getDecisionModifications(activeId, s) : Promise.resolve({ items: [] }),
      ]);
      return { d, audit: a.items, modifications: m.items };
    },
    [activeId],
    !!session && !!activeId
  );
  const scope = usePageReveal(!!list.data);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const items = list.data?.items ?? [];
    if (!q) return items;
    return items.filter((d) =>
      [d.decision_id, d.site_id, siteLabel(d.site_id), d.budget_allocation_key, d.created_by].some((v) => v.toLowerCase().includes(q))
    );
  }, [list.data, search]);

  const select = (id: string) => {
    setSelectedId(id);
    setFeedback(null);
    setActionError(null);
    router.replace(`/decisions?id=${encodeURIComponent(id)}`, { scroll: false });
    if (window.matchMedia("(max-width: 1279px)").matches) {
      requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" }));
    }
  };

  const onDone = (msg: { tone: "success" | "info"; text: string } | null, err: { status?: number; message: string } | null) => {
    setAction(null);
    setFeedback(msg);
    setActionError(err);
    // Always re-read authoritative server state after a transition attempt (success or conflict). Never replay.
    list.reload();
    detail.reload();
    kpis.reload();
  };

  const d = detail.data?.d;
  const pendingCount = (list.data?.items ?? []).filter((x) => x.approval_status === "pending_human_approval").length;

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Décisions"
        code="D01"
        title="Validations et audit"
        description="Examiner, approuver, modifier ou rejeter les recommandations de réapprovisionnement et consulter leur historique."
        actions={
          <div className="flex flex-wrap gap-2">
          <ExportLink href={`/api/proxy/api/v1/exports/recommendations.csv${status ? "?status=" + encodeURIComponent(status) : ""}`}>Exporter les recommandations</ExportLink>
          <Link href="/reapprovisionnement" className="inline-flex h-10 items-center rounded-[10px] border border-line-2 bg-surface px-4 text-sm font-semibold text-ink hover:bg-surface-2">
            Nouveau scénario
          </Link>
          </div>
        }
      />

      {!canApprove && session && (
        <Notice tone="info" title="Consultation seule">
          Votre rôle ({session.roles.map(roleLabel).join(", ")}) permet de consulter les décisions et leur historique, pas de les approuver ou de les rejeter.
        </Notice>
      )}

      <Panel title="Suivi des décisions" subtitle="Indicateurs calculés sur l’ensemble de vos décisions autorisées.">
        {kpis.error ? <ErrorState status={kpis.error.status} message={kpis.error.message} onRetry={kpis.reload} />
          : !kpis.data ? <LoadingBlock className="h-20" /> : (
            <dl className="grid grid-cols-2 gap-4 text-sm md:grid-cols-3 xl:grid-cols-6">
              <div><dt>En attente</dt><dd className="font-semibold">{formatInt(kpis.data.pending)}</dd></div>
              <div><dt>Examinées</dt><dd className="font-semibold">{formatInt(kpis.data.examined)}</dd></div>
              <div><dt>Approuvées</dt><dd className="font-semibold">{formatInt(kpis.data.accepted)}</dd></div>
              <div><dt>Modifiées</dt><dd className="font-semibold">{formatInt(kpis.data.modified)}</dd></div>
              <div><dt>Rejetées</dt><dd className="font-semibold">{formatInt(kpis.data.rejected)}</dd></div>
              <div><dt>Délai médian (min)</dt><dd className="font-semibold">{formatDecimal(
                kpis.data.median_time_to_decision_s === null ? null : kpis.data.median_time_to_decision_s / 60, 1)}</dd></div>
            </dl>
          )}
      </Panel>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(340px,420px)_minmax(0,1fr)]">
        {/* Queue */}
        <Panel
          title="File de décisions"
          subtitle={list.data ? `${formatInt(list.data.total_count)} décisions · ${formatInt(pendingCount)} en attente dans cette vue` : undefined}
          bodyClassName="p-0"
          className="xl:sticky xl:top-[84px]"
        >
          <div className="space-y-3 px-5 pb-4 sm:px-6">
            <SegmentedControl<StatusFilter>
              ariaLabel="Filtrer par statut"
              size="sm"
              fill
              value={status}
              onChange={setStatus}
              options={[
                { value: "", label: "Toutes" },
                { value: "pending_human_approval", label: "En attente" },
                { value: "approved", label: "Approuvées" },
                { value: "modified", label: "Modifiées" },
                { value: "rejected", label: "Rejetées" },
              ]}
            />
            <div className="relative">
              <label htmlFor="dec-search" className="sr-only">
                Rechercher une décision
              </label>
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-4" aria-hidden />
              <input id="dec-search" className="field pl-9" placeholder="Identifiant, site, clé budgétaire…" value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
          </div>
          {list.error ? (
            <div className="px-5 pb-5">
              <ErrorState status={list.error.status} message={list.error.message} onRetry={list.reload} />
            </div>
          ) : !list.data ? (
            <LoadingBlock className="mx-5 mb-5 h-[320px] border-0 shadow-none" />
          ) : filtered.length === 0 ? (
            <div className="px-5 pb-5">
              <EmptyState title="Aucune décision" description="Aucune décision ne correspond à ce filtre." />
            </div>
          ) : (
            <ul className="scroll-area max-h-[640px] divide-y divide-line overflow-y-auto border-t border-line" aria-label="Décisions">
              {filtered.map((item) => {
                const st = approvalStatus(item.approval_status);
                const active = item.decision_id === activeId;
                const finalMinor = modifiedExpenditureMinor(item);
                return (
                  <li key={item.decision_id}>
                    <button
                      type="button"
                      onClick={() => select(item.decision_id)}
                      aria-current={active ? "true" : undefined}
                      className={cx(
                        "relative block w-full px-5 py-3.5 text-left transition-colors sm:px-6",
                        active ? "bg-lavender-2" : "hover:bg-surface-2"
                      )}
                    >
                      {active && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-indigo" />}
                      <span className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-[12px] font-semibold text-ink">{item.decision_id}</span>
                        <StatusPill tone={st.tone}>{st.label}</StatusPill>
                      </span>
                      <span className="mt-1.5 flex items-center justify-between gap-2 text-[12.5px] text-ink-3">
                        <span className="truncate">
                          {siteLabel(item.site_id)} · {item.budget_allocation_key}
                        </span>
                        {finalMinor === null && (
                          <span className="num shrink-0 font-semibold text-ink-2">{formatMinor(item.total_expenditure_minor)}</span>
                        )}
                      </span>
                      {finalMinor !== null && (
                        <span className="mt-1 block space-y-0.5 text-[12.5px]">
                          <span className="flex justify-between gap-2 font-bold text-midnight">
                            Dépense finale <span className="num shrink-0">{formatMinor(finalMinor)}</span>
                          </span>
                          <span className="flex justify-between gap-2 text-ink-3">
                            Dépense recommandée <span className="num shrink-0">{formatMinor(item.total_expenditure_minor)}</span>
                          </span>
                        </span>
                      )}
                      <span className="mt-0.5 block text-[11.5px] text-ink-3">
                        {formatIsoDateTimeFr(item.created_at)} · {item.created_by}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        {/* Review */}
        <div ref={detailRef} className="min-w-0 scroll-mt-24 space-y-5">
          {feedback && (
            <div role="status" className="flex items-start gap-2.5 rounded-[14px] border border-[#bfe3d6] bg-healthy-soft px-4 py-3 text-[13px] text-healthy-ink">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{feedback.text}</span>
            </div>
          )}
          {actionError && (
            <ErrorState
              status={actionError.status}
              message={
                actionError.status === 409
                  ? "La décision a changé entre-temps (déjà traitée, recommandation modifiée ou budget partagé déjà engagé). L'état affiché vient d'être rechargé depuis le serveur ; vérifiez-le avant toute nouvelle action."
                  : actionError.status === 403
                    ? "Votre rôle ou votre périmètre ne permet pas cette action."
                    : actionError.message
              }
            />
          )}
          {!activeId ? (
            list.data ? <EmptyState title="Aucune décision sélectionnée" description="Choisissez une décision dans la file." /> : null
          ) : detail.error ? (
            <ErrorState status={detail.error.status} message={detail.error.message} onRetry={detail.reload} />
          ) : !d ? (
            <LoadingBlock className="h-[520px]" label="Chargement de la décision" />
          ) : (
            <div aria-busy={detail.loading} className={cx("space-y-5", detail.loading && "opacity-60")}>
              <ReviewPanel d={d} canApprove={canApprove} onAction={(a) => { setFeedback(null); setActionError(null); setAction(a); }} />
              {!!detail.data?.modifications.length && (
                <Panel title="Historique des quantités modifiées">
                  <ul className="space-y-2">
                    {detail.data.modifications.map((line) => (
                      <li key={line.product_id}>
                        <strong>{line.product_id}</strong> · {formatInt(line.original_qty)} → {formatInt(line.modified_qty)} u
                        · {formatMinor(line.modified_line_cost_minor)} · {line.actor_sub} · {formatIsoDateTimeFr(line.created_at)}
                        <p>{line.reason}</p>
                      </li>
                    ))}
                  </ul>
                </Panel>
              )}
              <AuditTimeline items={detail.data?.audit ?? []} />
            </div>
          )}
        </div>
      </div>

      {d && action && <TransitionDialog d={d} action={action} onCancel={() => setAction(null)} onDone={onDone} />}
    </div>
  );
}

function ReviewPanel({ d, canApprove, onAction }: { d: DecisionDetailResponse; canApprove: boolean; onAction: (a: Action) => void }) {
  const st = approvalStatus(d.approval_status);
  const solver = solverStatus(d.solver_status);
  const pending = d.approval_status === "pending_human_approval";
  const finalMinor = modifiedExpenditureMinor(d);
  const finalSpan = finalMinor === null ? undefined : "md:col-span-2";
  const ratio = d.total_budget_minor > 0 ? d.total_expenditure_minor / d.total_budget_minor : 0;
  return (
    <Panel
      title={
        <span className="flex flex-wrap items-center gap-2.5">
          <span className="font-mono text-[14px]">{d.decision_id}</span>
          <StatusPill tone={st.tone}>{st.label}</StatusPill>
        </span>
      }
      subtitle={`${siteLabel(d.site_id)} · clé ${d.budget_allocation_key} · créée le ${formatIsoDateTimeFr(d.created_at)} par ${d.created_by}`}
      actions={
        canApprove && pending ? (
          <div className="flex flex-wrap gap-2">
            {d.has_feasible_incumbent && d.result.recommendations.length > 0 && (
              <Button variant="secondary" onClick={() => onAction("modify")}>Modifier</Button>
            )}
            <Button variant="danger" onClick={() => onAction("reject")}>
              <XCircle className="h-4 w-4" aria-hidden /> Rejeter
            </Button>
            <Button variant="success" onClick={() => onAction("approve")}>
              <CheckCircle2 className="h-4 w-4" aria-hidden /> Approuver
            </Button>
          </div>
        ) : null
      }
    >
      <div className="grid gap-5 md:grid-cols-4">
        {finalMinor !== null && (
          <div className="md:col-span-2">
            <p className="text-[12.5px] font-semibold text-ink-3">Dépense finale</p>
            <p className="num mt-2 text-[32px] font-extrabold leading-none tracking-[-0.03em] text-indigo">{formatMinor(finalMinor)}</p>
            <p className="mt-2 text-xs text-ink-3">après modification des quantités</p>
          </div>
        )}
        <div className="md:col-span-2">
          <p className="text-[12.5px] font-semibold text-ink-3">Dépense recommandée</p>
          <p className="num mt-2 text-[32px] font-extrabold leading-none tracking-[-0.03em] text-midnight">{formatMinor(d.total_expenditure_minor)}</p>
          <div className="mt-3">
            <RatioBar value={ratio} max={1} label="Part du budget" height={7} />
          </div>
          <p className="num mt-2 text-xs text-ink-3">
            sur {formatMinor(d.total_budget_minor)} · reste {formatMinor(d.remaining_budget_minor)}
          </p>
        </div>
        <Metric size="md" className={finalSpan} label="Quantité" value={formatInt(d.total_recommended_units)} unit="u" />
        <Metric size="md" className={finalSpan} label="Non couvert" value={formatInt(d.total_uncovered_units)} unit="u" tone={d.total_uncovered_units > 0 ? "critical" : "healthy"} />
      </div>

      <Notice
        tone="warning"
        className="mt-5"
        title={d.result.is_simulated ? "Recommandation simulée — hypothèses de démonstration" : "Recommandation sans données opérationnelles vérifiées"}
      >
        <span data-decision-provenance>
          Prévisions du jeu <span className="font-mono">{d.dataset}</span>
          {d.result.is_simulated ? " (données synthétiques)" : ""}. Coûts d&apos;acquisition, stocks disponibles, réceptions attendues, délais,
          minimums de commande et budget sont des <strong>hypothèses saisies dans le scénario</strong>, pas des données opérationnelles réelles.
          Aucune commande fournisseur n&apos;est transmise. Les décisions ne sont pas disponibles pour FreshRetailNet-LT : ce jeu ne contient ni stock,
          ni coût, ni fournisseur.
        </span>
      </Notice>

      <div className="mt-5 rounded-[12px] border border-line bg-surface-2 p-4">
        <p className="flex items-center gap-2 text-[12.5px] font-bold text-midnight">
          <ShieldCheck className="h-4 w-4 text-indigo" aria-hidden /> Recommandation examinée
        </p>
        <p className="mt-1 text-xs text-ink-3">La validation porte exactement sur cette empreinte ; si la recommandation change côté serveur, l&apos;action est refusée.</p>
        <p className="mt-2 break-all font-mono text-[11.5px] text-ink-2">{d.recommendation_digest}</p>
      </div>

      <div className="scroll-area mt-5 overflow-x-auto">
        <table className="data-table min-w-[720px]" data-stack>
          <caption className="sr-only">Lignes de la recommandation</caption>
          <thead>
            <tr>
              <th scope="col">Produit</th>
              <th scope="col">Priorité</th>
              <th scope="col" className="text-right">Besoin net</th>
              <th scope="col" className="text-right">Quantité</th>
              <th scope="col" className="text-right">Non couvert</th>
              <th scope="col" className="text-right">Coût de ligne</th>
            </tr>
          </thead>
          <tbody>
            {d.result.recommendations
              .slice()
              .sort((a, b) => a.priority_rank - b.priority_rank)
              .map((r) => (
                <tr key={r.product_id}>
                  <td className="font-semibold text-ink">{r.product_id}</td>
                  <td data-label="Priorité">{PRIORITY_LABELS[r.priority_tier] ?? r.priority_tier}</td>
                  <td data-label="Besoin net" className="num text-right">{formatInt(r.net_requirement_units)}</td>
                  <td data-label="Quantité" className="num text-right font-bold text-midnight">{formatInt(r.recommended_order_qty)}</td>
                  <td data-label="Non couvert" className={cx("num text-right", r.remaining_uncovered_units > 0 && "font-semibold text-critical-ink")}>{formatInt(r.remaining_uncovered_units)}</td>
                  <td data-label="Coût de ligne" className="num whitespace-nowrap text-right">
                    {r.estimated_line_cost} {r.currency}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <div className="mt-5 border-t border-line pt-5">
        <KeyValue
          columns={3}
          items={[
            { k: "Solveur", v: <StatusPill tone={solver.tone}>{solver.label}</StatusPill> },
            { k: "Écart d'optimalité", v: d.optimality_gap == null ? "—" : `${formatDecimal(d.optimality_gap * 100, 4)} %` },
            { k: "Temps de résolution", v: `${formatDecimal(d.solve_time_ms, 1)} ms` },
            { k: "Décidée par", v: d.decided_by ?? "—" },
            { k: "Décidée le", v: d.decided_at ? formatIsoDateTimeFr(d.decided_at) : "—" },
            { k: "Motif", v: d.decision_reason ?? "—" },
            { k: "Modèle de prévision", v: d.forecast_model_identity, mono: true },
            { k: "Snapshot des prévisions", v: shortHash(d.forecast_snapshot_id, 16), mono: true },
            { k: "Empreinte des entrées", v: shortHash(d.input_digest, 16), mono: true },
          ]}
        />
      </div>
    </Panel>
  );
}

function TransitionDialog({
  d,
  action,
  onCancel,
  onDone,
}: {
  d: DecisionDetailResponse;
  action: Action;
  onCancel: () => void;
  onDone: (msg: { tone: "success" | "info"; text: string } | null, err: { status?: number; message: string } | null) => void;
}) {
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const errId = useId();
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const modified = action === "modify";
  const lines = d.result.recommendations
    .filter((row) => quantities[row.product_id] !== undefined && quantities[row.product_id] !== String(row.recommended_order_qty))
    .map((row) => ({ product_id: row.product_id, quantity: Number(quantities[row.product_id]) }));
  const quantitiesValid = lines.length > 0 && lines.every(({ product_id, quantity }) =>
    /^\d+$/.test(quantities[product_id]) && Number.isInteger(quantity) && quantity <= 1_000_000
  );
  const valid = reason.trim().length >= 3 && (!modified || quantitiesValid);
  const approve = action === "approve";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!valid || submitting) return;
    setSubmitting(true);
    const payload = { reason: reason.trim(), expected_recommendation_digest: d.recommendation_digest };
    try {
      const out = modified
        ? await apiClient.modifyDecision(d.decision_id, { ...payload, expected_row_version: d.row_version, lines })
        : approve ? await apiClient.approveDecision(d.decision_id, payload) : await apiClient.rejectDecision(d.decision_id, payload);
      onDone(
        {
          tone: "success",
          text:
            out.approval_status === "approved"
              ? `Décision ${out.decision_id} approuvée par ${out.decided_by}. Aucune commande fournisseur n'a été transmise.`
              : modified ? `Décision ${out.decision_id} modifiée par ${out.decided_by}.`
                : `Décision ${out.decision_id} rejetée par ${out.decided_by}.`,
        },
        null
      );
    } catch (err) {
      const status = err instanceof ApiClientError ? err.status : undefined;
      if (status === 401) {
        window.location.assign(`/connexion?reason=expired&next=${encodeURIComponent(`/decisions?id=${d.decision_id}`)}`);
        return;
      }
      onDone(null, { status, message: err instanceof Error ? err.message : "La transition a échoué." });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog
      open
      onClose={submitting ? () => {} : onCancel}
      role="alertdialog"
      title={modified ? "Modifier les quantités" : approve ? "Approuver cette recommandation ?" : "Rejeter cette recommandation ?"}
      description={
        modified ? "Les quantités initiales et votre justification seront conservées dans le journal." : approve
          ? "L'approbation est enregistrée dans le journal d'audit. Elle ne déclenche aucune commande fournisseur."
          : "Le rejet est définitif pour cette décision et enregistré dans le journal d'audit."
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <dl className="grid grid-cols-2 gap-3 rounded-[12px] border border-line bg-surface-2 p-4 text-[13px]">
          <div>
            <dt className="text-[11.5px] font-semibold text-ink-3">Décision</dt>
            <dd className="font-mono text-[12px] font-semibold text-ink">{d.decision_id}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] font-semibold text-ink-3">Site</dt>
            <dd className="font-semibold text-ink">{siteLabel(d.site_id)}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] font-semibold text-ink-3">Dépense</dt>
            <dd className="num font-semibold text-ink">{formatMinor(d.total_expenditure_minor)}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] font-semibold text-ink-3">Empreinte</dt>
            <dd className="font-mono text-[12px] text-ink">{shortHash(d.recommendation_digest, 12)}</dd>
          </div>
        </dl>
        {modified && (
          <fieldset className="space-y-3">
            <legend className="font-semibold">Quantités à commander</legend>
            {d.result.recommendations.map((line) => (
              <label key={line.product_id} className="block">
                <span>{line.product_id} · proposition {formatInt(line.recommended_order_qty)} u</span>
                <input className="field" type="number" min={0} max={1000000} step={1}
                  value={quantities[line.product_id] ?? String(line.recommended_order_qty)}
                  onChange={(event) => setQuantities((prev) => ({ ...prev, [line.product_id]: event.target.value }))} />
              </label>
            ))}
            {quantitiesValid && <p role="status">{formatInt(lines.reduce((total, line) => total + line.quantity, 0))} unités sur les lignes modifiées. Le serveur vérifie les contraintes au moment de la confirmation.</p>}
          </fieldset>
        )}
        <div>
          <label htmlFor="transition-reason" className="mb-1.5 block text-[13px] font-semibold text-ink-2">
            Motif <span className="font-normal text-ink-3">(3 caractères minimum)</span>
          </label>
          <textarea
            id="transition-reason"
            data-autofocus
            rows={3}
            className="field min-h-[88px] resize-y py-2.5"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            onBlur={() => setTouched(true)}
            aria-invalid={touched && !valid ? true : undefined}
            aria-describedby={touched && !valid ? errId : undefined}
            maxLength={500}
          />
          {touched && !valid && (
            <p id={errId} role="alert" className="mt-1.5 text-[12px] font-semibold text-critical-ink">
              {reason.trim().length < 3 ? "Indiquez un motif explicite d’au moins 3 caractères." : "Modifiez au moins une quantité avec un entier valide."}
            </p>
          )}
        </div>
        <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onCancel} disabled={submitting}>
            Annuler
          </Button>
          <Button type="submit" variant={approve ? "success" : "danger"} disabled={submitting}>
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : approve ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : <XCircle className="h-4 w-4" aria-hidden />}
            {submitting ? "Enregistrement…" : modified ? "Confirmer la modification" : approve ? "Confirmer l'approbation" : "Confirmer le rejet"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function AuditTimeline({ items }: { items: DecisionAuditItem[] }) {
  const ref = useRef<HTMLOListElement>(null);
  const sorted = items.slice().sort((a, b) => a.created_at.localeCompare(b.created_at) || a.audit_id - b.audit_id);
  useEffect(() => {
    if (!ref.current || prefersReducedMotion()) return;
    const tween = gsap.fromTo(
      ref.current.querySelectorAll("[data-tl-item]"),
      { opacity: 0, x: -8 },
      { opacity: 1, x: 0, duration: DUR.component, ease: EASE.out, stagger: 0.06, clearProps: "transform,opacity" }
    );
    return () => {
      tween.kill();
    };
  }, [items]);
  return (
    <Panel title="Journal d'audit" subtitle="Ordre chronologique ; chaque transition est horodatée et signée par son auteur.">
      {sorted.length === 0 ? (
        <p className="text-sm text-ink-3">Aucun événement d&apos;audit.</p>
      ) : (
        <ol ref={ref} className="relative space-y-5 border-l-2 border-line pl-6">
          {sorted.map((a) => {
            const st = approvalStatus(a.new_status);
            return (
              <li key={a.audit_id} data-tl-item className="relative">
                <span
                  aria-hidden
                  className={cx(
                    "absolute -left-[31px] top-1 flex h-4 w-4 items-center justify-center rounded-full ring-4 ring-surface",
                    st.tone === "healthy" ? "bg-healthy" : st.tone === "brand" ? "bg-indigo" : "bg-ink-4"
                  )}
                />
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill tone={st.tone}>{a.previous_status ? `${approvalStatus(a.previous_status).label} → ${st.label}` : `Création · ${st.label}`}</StatusPill>
                  <time dateTime={a.created_at} className="text-xs text-ink-3">
                    {formatIsoDateTimeFr(a.created_at)}
                  </time>
                </div>
                <p className="mt-1.5 text-[13px] text-ink-2">
                  <strong className="font-semibold text-ink">{a.actor_sub}</strong>
                  {a.actor_roles.length > 0 && <span className="text-ink-3"> ({a.actor_roles.map(roleLabel).join(", ")})</span>}
                  {a.reason ? <span> — « {a.reason} »</span> : null}
                </p>
                <p className="mt-1 flex flex-wrap gap-x-4 font-mono text-[11px] text-ink-3">
                  <span>empreinte {shortHash(a.recommendation_digest, 12)}</span>
                  <span>corrélation {shortHash(a.correlation_id, 12)}</span>
                </p>
              </li>
            );
          })}
        </ol>
      )}
      <p className="mt-5 flex items-center gap-1.5 text-xs text-ink-3">
        <Eye className="h-3.5 w-3.5" aria-hidden /> Journal en lecture seule.
      </p>
    </Panel>
  );
}
