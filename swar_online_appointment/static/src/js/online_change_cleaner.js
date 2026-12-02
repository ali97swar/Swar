/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";

publicWidget.registry.OnlineChangeCleaner = publicWidget.Widget.extend({
    selector: '.portal-change-cleaner-page',

    start() {
        this._super(...arguments);
        this._initCurrentCleanerCards();
        this._initNewCleanerCards();
    },

    _initCurrentCleanerCards() {
        const inputs = this.el.querySelectorAll('.portal-current-cleaner-radio');
        if (!inputs.length) {
            return;
        }
        inputs.forEach((input) => {
            const card = input.closest('.portal-change-cleaner-card');
            if (!card) {
                return;
            }
            card.addEventListener('click', (ev) => {
                const radio = card.querySelector('.portal-current-cleaner-radio');
                if (!radio) {
                    return;
                }
                radio.checked = true;

                this.el.querySelectorAll('.portal-change-cleaner-card').forEach((c) => {
                    c.classList.remove('swar-cleaner-card-selected');
                });
                card.classList.add('swar-cleaner-card-selected');
            });
        });
    },

    _initNewCleanerCards() {
        const inputs = this.el.querySelectorAll('.portal-new-cleaner-radio');
        if (!inputs.length) {
            return;
        }
        inputs.forEach((input) => {
            const card = input.closest('.portal-change-cleaner-card');
            if (!card) {
                return;
            }
            card.addEventListener('click', (ev) => {
                const radio = card.querySelector('.portal-new-cleaner-radio');
                if (!radio) {
                    return;
                }
                radio.checked = true;

                this.el.querySelectorAll('.portal-change-cleaner-card').forEach((c) => {
                    c.classList.remove('swar-cleaner-card-selected');
                });
                card.classList.add('swar-cleaner-card-selected');
            });
        });
    },
});
