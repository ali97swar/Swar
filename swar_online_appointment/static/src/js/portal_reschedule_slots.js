/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";

publicWidget.registry.OnlineRescheduleSlots = publicWidget.Widget.extend({
    selector: '.portal-reschedule-page',

    start() {
        this._super(...arguments);
        this._initSlotButtons();
    },

    _initSlotButtons() {
        // hidden input that will hold the time (HH:MM)
        const hidden = this.el.querySelector('input[name="new_from_hour"]');
        if (!hidden) {
            return;
        }

        const submitBtn = this.el.querySelector('button.btn-swar-primary');

        // all reschedule slot chips
        const buttons = this.el.querySelectorAll('.sw-reschedule-slot');
        if (!buttons.length) {
            return;
        }

        const updateSubmitState = () => {
            if (!submitBtn) {
                return;
            }
            submitBtn.disabled = !hidden.value;
        };

        hidden.value = '';
        updateSubmitState();

        buttons.forEach((btn) => {
            btn.addEventListener('click', (ev) => {
                ev.preventDefault();
                const val = btn.getAttribute('data-value');

                if (val) {
                    hidden.value = val;
                }

                buttons.forEach((b2) => {
                    b2.classList.remove('active');
                    b2.classList.remove('swar-slot-chip--selected');
                });

                btn.classList.add('active');
                btn.classList.add('swar-slot-chip--selected');

                updateSubmitState();
            });
        });
    },
});
