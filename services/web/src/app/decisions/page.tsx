"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardCheck, Clock, FileCheck2, ShieldAlert, XCircle } from "lucide-react";
import { apiClient, ApiClientError } from "@/lib/api-client";
import type {
  DecisionAuditItem,
  DecisionDetailResponse,
  DecisionListItem,
} from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, SkeletonPanel } from "@/components/StatusStates";

const APPROVAL_FR: Record<string, { label: string; cls: string }> = {
  pending_human_approval: { label: "En attente de validation", cls: "bg-amber-50 text-amber-800 border-amber-200" },
  approved: { label: "Approuvée (interne synthétique)", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  rejected: { label: "Rejetée", cls: "bg-rose-50 text-rose-700 border-rose-200" },
  expired: { label: "Expirée / obsolète", cls: "bg-slate-100 text-slate-700 border-slate-200" },
  superseded: { label: "Remplacée", cls: "bg-slate-100 text-slate-700 border-slate-200" },
};

function minorToMad(minor: number): string {
  return `${(minor / 100).toFixed(2)} MAD`;
}

export default function DecisionsWorkflowPage() {
  const { session } = useSession();
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [list, setList] = useState<DecisionListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<DecisionDetailResponse | null>(null);
  const [audit, setAudit] = useState<DecisionAuditItem[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Confirmation modal state
  const [modalAction, setModalAction] = useState<"approve" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const canApprove = Boolean(session?.roles.some((r) => r === "approver" || r === "admin"));

  useEffect(() => {
    if (typeof window !== "undefined") {
      const sp = new URLSearchParams(window.location.search);
      const qId = sp.get("id");
      if (qId) setSelectedId(qId);
    }
  }, []);

  const loadList = useCallback(() => {
    if (!session) return;
    const ctrl = new AbortController();
    setLoadingList(true);
    apiClient
      .listDecisions({ status: statusFilter || undefined, limit: 50 }, ctrl.signal)
      .then((res) => {
        setList(res.items);
        setSelectedId((prev) => prev || res.items[0]?.decision_id || "");
        setLoadingList(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement de l'historique des décisions.",
        });
        setLoadingList(false);
      });
    return () => ctrl.abort();
  }, [session, statusFilter]);

  useEffect(() => {
    return loadList();
  }, [loadList]);

  const loadDetail = useCallback((id: string) => {
    if (!session || !id) {
      setDetail(null);
      setAudit([]);
      return;
    }
    const ctrl = new AbortController();
    setLoadingDetail(true);
    Promise.all([apiClient.getDecision(id, ctrl.signal), apiClient.getDecisionAudit(id, ctrl.signal)])
      .then(([d, a]) => {
        setDetail(d);
        setAudit(a.items);
        setLoadingDetail(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement du détail de la décision.",
        });
        setLoadingDetail(false);
      });
    return () => ctrl.abort();
  }, [session]);

  useEffect(() => {
    return loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  const handleTransition = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !modalAction) return;
    if (reason.trim().length < 3) {
      setError({ message: "Veuillez saisir un motif explicite (minimum 3 caractères)." });
      return;
    }
    setSubmitting(true);
    setError(null);
    setFeedback(null);
    try {
      const payload = {
        reason: reason.trim(),
        expected_recommendation_digest: detail.recommendation_digest,
      };
      const out =
        modalAction === "approve"
          ? await apiClient.approveDecision(detail.decision_id, payload)
          : await apiClient.rejectDecision(detail.decision_id, payload);
      setFeedback(
        out.approval_status === "approved"
          ? `Décision ${out.decision_id} approuvée par ${out.decided_by} (validation interne synthétique — aucune commande fournisseur envoyée).`
          : `Décision ${out.decision_id} rejetée par ${out.decided_by}.`
      );
      setModalAction(null);
      setReason("");
      loadList();
      loadDetail(detail.decision_id);
    } catch (err) {
      const status = err instanceof ApiClientError ? err.status : undefined;
      setError({
        status,
        message: err instanceof Error ? err.message : "Échec de la transition de décision.",
      });
      // For HTTP 409 conflict (stale, duplicate, shared budget), refresh authoritative state immediately!
      if (status === 409) {
        loadList();
        loadDetail(detail.decision_id);
      }
      setModalAction(null);
    } finally {
      setSubmitting(false);
    }
  };

  const filtered = search.trim()
    ? list.filter(
        (d) =>
          d.decision_id.toLowerCase().includes(search.toLowerCase()) ||
          d.site_id.toLowerCase().includes(search.toLowerCase()) ||
          d.budget_allocation_key.toLowerCase().includes(search.toLowerCase())
      )
    : list;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            Gouvernance &amp; traçabilité · D01
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Validations humaines, historique &amp; journal d&apos;audit
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Revue des recommandations persistées, approbation/rejet transactionnel et historique d&apos;audit ordonné.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <input
            type="search"
            aria-label="Rechercher une décision"
            placeholder="Rechercher ID, site, enveloppe..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs text-[var(--stokora-text)]"
          />
          <select
            aria-label="Filtrer par statut"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
          >
            <option value="">Tous les statuts</option>
            <option value="pending_human_approval">En attente</option>
            <option value="approved">Approuvées</option>
            <option value="rejected">Rejetées</option>
            <option value="expired">Expirées</option>
          </select>
        </div>
      </div>

      {feedback ? (
        <div role="status" className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
          {feedback}
        </div>
      ) : null}
      {error ? <ErrorBanner status={error.status} message={error.message} /> : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left: Decision history list */}
        <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-4 lg:col-span-1">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[var(--stokora-navy)]">
            <ClipboardCheck className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
            Décisions ({filtered.length})
          </h2>
          {loadingList ? (
            <SkeletonPanel />
          ) : filtered.length === 0 ? (
            <EmptyState
              title="Aucune décision persistée"
              description="Créez une optimisation dans le module Réapprovisionnement pour générer une recommandation."
            />
          ) : (
            <div className="space-y-2 max-h-[600px] overflow-y-auto pr-1">
              {filtered.map((item) => {
                const st = APPROVAL_FR[item.approval_status] || { label: item.approval_status, cls: "bg-slate-100 text-slate-700 border-slate-200" };
                const active = item.decision_id === selectedId;
                return (
                  <button
                    key={item.decision_id}
                    type="button"
                    onClick={() => setSelectedId(item.decision_id)}
                    className={`w-full rounded-xl border p-3 text-left transition-colors ${
                      active
                        ? "border-[var(--stokora-navy)] bg-[var(--stokora-surface-subtle)]"
                        : "border-[var(--stokora-border)] bg-white hover:bg-[var(--stokora-surface)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-[var(--stokora-navy)]">{item.decision_id}</span>
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${st.cls}`}>{st.label}</span>
                    </div>
                    <p className="mt-1 text-xs text-[var(--stokora-text-muted)]">
                      {item.site_id} · {minorToMad(item.total_expenditure_minor)} / {minorToMad(item.total_budget_minor)} · {item.total_recommended_units} u
                    </p>
                    <p className="mt-0.5 text-[11px] text-[var(--stokora-text-muted)]">
                      Créée par {item.created_by} · {item.created_at.slice(0, 19).replace("T", " ")} UTC
                    </p>
                  </button>
                );
              })}
            </div>
          )}
        </MotionSection>

        {/* Right: Selected decision detail + approval actions + audit timeline */}
        <MotionSection className="space-y-5 lg:col-span-2">
          {loadingDetail ? (
            <SkeletonPanel />
          ) : !detail ? (
            <EmptyState
              title="Sélectionnez une décision"
              description="Choisissez une décision dans la liste pour examiner ses recommandations, ses digests et son journal d'audit."
            />
          ) : (
            <>
              <div className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-[var(--stokora-navy)]">
                      Revue de décision · <span className="font-mono">{detail.decision_id}</span>
                    </h2>
                    <p className="mt-1 text-xs text-[var(--stokora-text-muted)]">
                      Site : <strong>{detail.site_id}</strong> · Enveloppe : <code>{detail.budget_allocation_key}</code> · Snapshot :{" "}
                      <code>{detail.forecast_snapshot_id.slice(0, 12)}</code>
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-3 py-1 text-xs font-semibold ${
                      (APPROVAL_FR[detail.approval_status] || { cls: "bg-slate-100 text-slate-700 border-slate-200" }).cls
                    }`}
                  >
                    {(APPROVAL_FR[detail.approval_status] || { label: detail.approval_status }).label}
                  </span>
                </div>

                <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                    <dt className="text-[var(--stokora-text-muted)]">Dépense totale</dt>
                    <dd className="mt-1 font-bold text-[var(--stokora-navy)]">{minorToMad(detail.total_expenditure_minor)}</dd>
                  </div>
                  <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                    <dt className="text-[var(--stokora-text-muted)]">Plafond budget</dt>
                    <dd className="mt-1 font-semibold">{minorToMad(detail.total_budget_minor)}</dd>
                  </div>
                  <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                    <dt className="text-[var(--stokora-text-muted)]">Unités rec.</dt>
                    <dd className="mt-1 font-semibold">{detail.total_recommended_units} u</dd>
                  </div>
                  <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                    <dt className="text-[var(--stokora-text-muted)]">Solveur</dt>
                    <dd className="mt-1 font-semibold">{detail.solver_status}</dd>
                  </div>
                </dl>

                <div className="rounded-xl bg-[var(--stokora-surface)] p-3 text-[11px] text-[var(--stokora-text-muted)]">
                  Digest entrées : <code>{detail.input_digest.slice(0, 16)}…</code> · Digest recommandation :{" "}
                  <code>{detail.recommendation_digest.slice(0, 16)}…</code> · Modèle : <code>{detail.solver_model_version}</code>
                </div>

                {/* Role-aware Approval Actions */}
                {detail.approval_status === "pending_human_approval" ? (
                  canApprove ? (
                    <div className="flex flex-wrap items-center gap-3 pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          setModalAction("approve");
                          setReason("");
                        }}
                        className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                        Approuver la recommandation
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setModalAction("reject");
                          setReason("");
                        }}
                        className="inline-flex items-center gap-2 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        <XCircle className="h-4 w-4" aria-hidden="true" />
                        Rejeter
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                      <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>
                        Consultation uniquement : votre rôle (<code>{session?.roles.join(", ")}</code>) ne permet pas d&apos;approuver ou de rejeter (rôle <code>approver</code> requis côté serveur).
                      </span>
                    </div>
                  )
                ) : (
                  <p className="text-xs text-[var(--stokora-text-muted)]">
                    Décidée par <strong>{detail.decided_by || "—"}</strong> le{" "}
                    {detail.decided_at ? detail.decided_at.slice(0, 19).replace("T", " ") : "—"} UTC · Motif :{" "}
                    <em>{detail.decision_reason || "—"}</em>
                  </p>
                )}
              </div>

              {/* Ordered Append-Only Audit Timeline */}
              <div className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--stokora-navy)]">
                    <FileCheck2 className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
                    Journal d&apos;audit ordonné ({audit.length} entrées)
                  </h3>
                  <span className="text-[11px] text-[var(--stokora-text-muted)]">
                    Table PostgreSQL en ajout seul (droits RBAC + trigger ; non attesté WORM cryptographique)
                  </span>
                </div>
                <ol className="space-y-3">
                  {audit.map((a) => (
                    <li
                      key={a.audit_id}
                      className="flex items-start gap-3 rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-3 text-xs"
                    >
                      <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[var(--stokora-violet)]" aria-hidden="true" />
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold text-[var(--stokora-navy)]">
                          {a.previous_status ? `${a.previous_status} → ${a.new_status}` : a.new_status}
                        </p>
                        <p className="mt-0.5 text-[var(--stokora-text-muted)]">
                          Acteur : <strong>{a.actor_sub}</strong> ({a.actor_roles.join(", ")}) · Motif : {a.reason || "—"}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-[var(--stokora-text-muted)]">
                          #{a.audit_id} · {a.created_at.slice(0, 19).replace("T", " ")} UTC · corr={a.correlation_id}
                        </p>
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            </>
          )}
        </MotionSection>
      </div>

      {/* Explicit Human Confirmation Modal */}
      {modalAction && detail ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirmation de décision humaine"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B153B]/50 p-4"
        >
          <div className="w-full max-w-md rounded-2xl border border-[var(--stokora-border)] bg-white p-6 shadow-xl">
            <h3 className="text-base font-semibold text-[var(--stokora-navy)]">
              {modalAction === "approve" ? "Confirmer l'approbation interne" : "Confirmer le rejet"}
            </h3>
            <p className="mt-2 text-xs text-[var(--stokora-text-muted)] leading-relaxed">
              Décision <code>{detail.decision_id}</code> · Dépense :{" "}
              <strong>{minorToMad(detail.total_expenditure_minor)}</strong> ({detail.total_recommended_units} u) · Digest :{" "}
              <code>{detail.recommendation_digest.slice(0, 12)}</code>.
              {modalAction === "approve"
                ? " Cette action valide la recommandation synthétique en interne et n'envoie aucune commande fournisseur."
                : ""}
            </p>
            <form onSubmit={handleTransition} className="mt-4 space-y-4">
              <label className="block text-xs text-[var(--stokora-text-muted)]">
                <span className="mb-1 block font-medium">Motif de la décision (journalisé dans l&apos;audit)</span>
                <textarea
                  rows={3}
                  required
                  minLength={3}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Ex: Budget vérifié et couverture prioritaire validée"
                  className="w-full rounded-xl border border-[var(--stokora-border)] p-2.5 text-xs text-[var(--stokora-text)]"
                />
              </label>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setModalAction(null)}
                  className="rounded-xl border border-[var(--stokora-border)] px-4 py-2 text-xs font-medium text-[var(--stokora-text)]"
                >
                  Annuler
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className={`rounded-xl px-4 py-2 text-xs font-semibold text-white ${
                    modalAction === "approve" ? "bg-emerald-700 hover:bg-emerald-800" : "bg-rose-700 hover:bg-rose-800"
                  }`}
                >
                  {submitting ? "Traitement..." : modalAction === "approve" ? "Confirmer l'approbation" : "Confirmer le rejet"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}
