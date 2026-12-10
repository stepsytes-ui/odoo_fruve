/** @odoo-module */

import { onWillStart } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { user } from "@web/core/user";
import { SwitchCompanyMenu } from "@web/webclient/switch_company_menu/switch_company_menu";

patch(SwitchCompanyMenu.prototype, {
    setup() {
        super.setup(...arguments);
        this._restrictCompanySwitch = false;

        const originalOpen = this.dropdown.open.bind(this.dropdown);
        this.dropdown.open = () => {
            if (this._restrictCompanySwitch) {
                return;
            }
            return originalOpen();
        };

        onWillStart(async () => {
            const [isSystem, isSupervisorMultiempresa] = await Promise.all([
                user.hasGroup("base.group_system"),
                user.hasGroup("employee_modifications.group_supervisor_multiempresa"),
            ]);
            if (isSystem || isSupervisorMultiempresa) {
                return;
            }
            const [isAlmacenista, isEncargado] = await Promise.all([
                user.hasGroup("Warehouse_Management.group_compras_almacenista"),
                user.hasGroup("Warehouse_Management.group_compras_encargado"),
            ]);
            this._restrictCompanySwitch = Boolean(isAlmacenista || isEncargado);
        });
    },

    get isSingleCompany() {
        if (this._restrictCompanySwitch) {
            return true;
        }
        return super.isSingleCompany;
    },

    confirm() {
        if (this._restrictCompanySwitch) {
            this.dropdown?.close();
            return;
        }
        return super.confirm(...arguments);
    },
});
