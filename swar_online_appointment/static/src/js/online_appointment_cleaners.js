/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";
import { jsonrpc } from "@web/core/network/rpc_service";
import { _t } from "@web/core/l10n/translation";

publicWidget.registry.SwarOnlineAppointmentCleaners = publicWidget.Widget.extend({
    selector: "#swar-online-appointment-cleaners",

    events: {
        "click .swar-cleaner-card": "_onCardClicked",
        "click #swar-step2-next": "_onNextClicked",
    },

    start() {
        this._updateNextState();
        this._updateSelectedSummary();
        return this._super(...arguments);
    },

    _getCsrfToken() {
        const input = this.el.querySelector("input[name='csrf_token']");
        if (input && input.value) {
            return input.value;
        }
        return (window.odoo && window.odoo.csrf_token) || "";
    },

    _onCardClicked(ev) {
        const card = ev.currentTarget;
        const checkbox = card.querySelector("input[name='cleaner_ids']");
        if (!checkbox) {
            return;
        }

        if (ev.target !== checkbox) {
            checkbox.checked = !checkbox.checked;
        }

        card.classList.toggle("swar-cleaner-card--selected", checkbox.checked);
        this._updateNextState();
        this._updateSelectedSummary();
    },

    _updateNextState() {
        const nextBtn = this.el.querySelector("#swar-step2-next");
        if (!nextBtn) {
            return;
        }
        const anyChecked = this.el.querySelector("input[name='cleaner_ids']:checked");
        nextBtn.disabled = !anyChecked;
    },

    _updateSelectedSummary() {
        const summary = this.el.querySelector("#swar-selected-cleaners-summary");
        if (!summary) {
            return;
        }

        const selectedCards = this.el.querySelectorAll(".swar-cleaner-card--selected");
        if (!selectedCards.length) {
            summary.innerHTML = `
                <span class="text-muted">
                    ${_t("No cleaners selected yet.")}
                </span>
            `;
            return;
        }

        const pills = [];
        selectedCards.forEach((card) => {
            const name = card.dataset.cleanerName || "";
            const country = card.dataset.cleanerCountry || "";

            let meta = [];
            if (country) {
                meta.push(country);
            }

            // Schedule display intentionally hidden (kept for later use)
            // const sched = card.dataset.cleanerSchedule || "";
            // if (sched) {
            //     meta.push(sched);
            // }

            const metaText = meta.length
                ? ` <span class="text-muted">(${meta.join(" - ")})</span>`
                : "";
            pills.push(
                `<span class="badge rounded-pill bg-light text-dark border me-1 mb-1">
                    ${name}${metaText}
                </span>`
            );
        });

        summary.innerHTML = `
            <div class="mb-1 fw-semibold">
                ${_t("Selected cleaner(s):")}
            </div>
            <div>${pills.join("")}</div>
        `;
    },

    async _onNextClicked(ev) {
        ev.preventDefault();
        const checked = this.el.querySelectorAll("input[name='cleaner_ids']:checked");
        const ids = [...checked].map((el) => parseInt(el.value));

        if (!ids.length) {
            return;
        }

        const res = await jsonrpc("/online-appointment/step2/save", {
            cleaner_ids: ids,
            csrf_token: this._getCsrfToken(),
        });
        if (res && res.ok === false && res.error) {
            if (res.unavailable_ids && res.unavailable_ids.length) {
                res.unavailable_ids.forEach((id) => {
                    const card = this.el.querySelector(`.swar-cleaner-card[data-cleaner-id='${id}']`);
                    if (!card) {
                        return;
                    }
                    const checkbox = card.querySelector("input[name='cleaner_ids']");
                    if (checkbox) {
                        checkbox.checked = false;
                    }
                    card.classList.remove("swar-cleaner-card--selected");
                    card.classList.add("d-none");
                });
                this._updateNextState();
                this._updateSelectedSummary();
            }
            alert(res.error);
            return;
        }
        window.location = (res && res.next_url) || "/online-appointment/details";
    },
});
