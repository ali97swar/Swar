/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";
import { jsonrpc } from "@web/core/network/rpc_service";
import { _t } from "@web/core/l10n/translation";

publicWidget.registry.SwarOnlineAppointmentDetails = publicWidget.Widget.extend({
    selector: "#swar-online-appointment-details",

    events: {
        "click #swar-step3-next": "_onNextClicked",
        "click #swar-step3-back": "_onBackClicked",
        "click .swar-address-card": "_onAddressCardClicked",
        "click .swar-address-card-edit": "_onAddressEditClicked",
        "click #swar-share-location": "_onShareLocationClicked",
    },

    start() {
        return this._super.apply(this, arguments);
    },

    _onShareLocationClicked(ev) {
        ev.preventDefault();

        const input = this.el.querySelector("input[name='map_location']");
        if (!input) {
            return;
        }

        if (!navigator.geolocation) {
            alert(_t("Geolocation is not supported by this browser."));
            return;
        }

        navigator.geolocation.getCurrentPosition(
            (pos) => {
                const lat = pos.coords.latitude;
                const lng = pos.coords.longitude;
                if (lat === undefined || lng === undefined) {
                    alert(_t("Could not read your location. Please paste a Google Maps link."));
                    return;
                }
                input.value = `https://www.google.com/maps?q=${lat},${lng}`;
                input.dispatchEvent(new Event("input", { bubbles: true }));
            },
            () => {
                alert(_t("Unable to access your location. Please allow location access or paste a Google Maps link."));
            },
            {
                enableHighAccuracy: true,
                timeout: 10000,
            }
        );
    },

    // ============= Address cards =============

    _onAddressCardClicked(ev) {
        // If user clicked directly on the Edit link, let _onAddressEditClicked handle it
        if (ev.target.closest(".swar-address-card-edit")) {
            return;
        }

        const card = ev.currentTarget;
        if (!card) {
            return;
        }

        this._selectAddressCard(card);
        // Fill the form from this card on normal click
        this._fillFormFromCard(card, false);
    },

    _onAddressEditClicked(ev) {
        ev.preventDefault();
        ev.stopPropagation();  // don't trigger the parent card click again

        const card = ev.currentTarget.closest(".swar-address-card");
        if (!card) {
            return;
        }

        this._selectAddressCard(card);
        this._fillFormFromCard(card, true);  // true = focus name field
    },

    _selectAddressCard(card) {
        const all = this.el.querySelectorAll(".swar-address-card");
        all.forEach((c) => c.classList.remove("swar-address-card--selected"));
        card.classList.add("swar-address-card--selected");

        // Update hidden shipping id
        const hidden = this.el.querySelector("#swar-partner-shipping-id");
        if (hidden) {
            hidden.value = card.dataset.id || "";
        }
    },

    _fillFormFromCard(card, focusName) {
        if (!card) {
            return;
        }

        const isNew = card.dataset.id === "new";

        // If "Add address" card: clear address-only fields
        if (isNew) {
            const addressFields = ["street", "building", "block", "map_location"];
            addressFields.forEach((fieldName) => {
                const input = this.el.querySelector(`[name='${fieldName}']`);
                if (input) {
                    input.value = "";
                }
            });

            const areaSelect = this.el.querySelector("select[name='city_area_id']");
            if (areaSelect) {
                areaSelect.value = "";
            }

            // Do NOT touch contact_name / phone / whatsapp for new address
        } else {
            // Existing address: fill from data-* attributes
            const mapping = {
                contact_name: "contactName",
                phone: "phone",
                whatsapp: "whatsapp",
                street: "street",
                building: "building",
                block: "block",
                map_location: "mapLocation",
            };

            for (const [fieldName, dataKey] of Object.entries(mapping)) {
                const input = this.el.querySelector(`[name='${fieldName}']`);
                if (!input) {
                    continue;
                }
                // dataset keys follow camelCase for data-contact-name -> contactName
                const raw = card.dataset[dataKey];
                if (raw !== undefined) {
                    input.value = raw || "";
                }
            }

            // City / area from data-city-area-id
            const areaSelect = this.el.querySelector("select[name='city_area_id']");
            if (areaSelect) {
                const areaId = card.dataset.cityAreaId || "";
                if (areaId) {
                    areaSelect.value = areaId;
                }
            }
        }

        if (focusName) {
            const nameInput = this.el.querySelector("[name='contact_name']");
            if (nameInput) {
                nameInput.focus();
                nameInput.select();
            }
        }
    },

    // ============= Phone validation (via backend phone_validation) =============

    async _validatePhoneField(input, value) {
        if (!input) {
            return true;
        }

        input.setCustomValidity("");

        value = (value || "").trim();
        if (!value) {
            return true;
        }

        try {
            const result = await jsonrpc("/online_appointment/phone/validate", {
                number: value,
                country_code: "BH",
            });

            if (!result || !result.valid) {
                const msg = (result && result.message) || _t("Invalid phone number.");
                input.setCustomValidity(msg);
                input.reportValidity();
                return false;
            }

            if (result.formatted) {
                input.value = result.formatted;
            }

            return true;
        } catch (err) {
            console.error("Phone validation RPC failed", err);
            input.setCustomValidity(_t("Could not validate phone number, please try again."));
            input.reportValidity();
            return false;
        }
    },

    // ============= Navigation & save =============

    async _onNextClicked(ev) {
        ev.preventDefault();

        const form = this.el.querySelector("#swar-step3-form");
        if (!form) {
            return;
        }

        const phoneInput = form.querySelector("input[name='phone']");
        const whatsappInput = form.querySelector("input[name='whatsapp']");

        if (phoneInput) {
            phoneInput.setCustomValidity("");
        }
        if (whatsappInput) {
            whatsappInput.setCustomValidity("");
        }

        if (!form.checkValidity()) {
            form.reportValidity();
            return;
        }

        const data = new FormData(form);
        const payload = {};
        for (const [key, value] of data.entries()) {
            payload[key] = value;
        }

        const phone = (payload.phone || "").trim();
        const whatsapp = (payload.whatsapp || "").trim();

        if (!phone && !whatsapp) {
            alert(_t("Please enter at least a Phone or WhatsApp number."));
            return;
        }

        const hasPhone = !!phone;
        const hasWhatsApp = !!whatsapp;

        let phoneOk = true;
        let whatsappOk = true;

        if (hasPhone) {
            phoneOk = await this._validatePhoneField(phoneInput, phone);
        }
        if (hasWhatsApp) {
            whatsappOk = await this._validatePhoneField(whatsappInput, whatsapp);
        }

        if ((hasPhone && !phoneOk) || (hasWhatsApp && !whatsappOk)) {
            return;
        }

        if (!("is_tool" in payload)) {
            payload.is_tool = false;
        }

        const res = await jsonrpc("/online-appointment/step3/save", payload);

        if (res && res.ok === false && res.error) {
            alert(res.error);
            return;
        }

        if (res && res.redirect) {
            window.location = res.redirect;
        } else {
            window.location = (res && res.next_url) || "/online-appointment/review";
        }
    },

    _onBackClicked(ev) {
        ev.preventDefault();
        const href = ev.currentTarget.getAttribute("href") || "/online-appointment";
        window.location = href;
    },
});
