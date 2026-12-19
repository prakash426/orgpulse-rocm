import { LightningElement, api, track } from 'lwc';
import getTierPercent from '@salesforce/apex/LeadTriggerHandler.getTierPercent';

// Synthetic v2 component. References Discount_Tier__c.Tier_Percent__c
// through the Apex hook above; the suite joins this file to the quote
// and tier objects by these exact strings.
const TIER_PERCENT_FIELD = 'Discount_Tier__c.Tier_Percent__c';

export default class DiscountCalculator extends LightningElement {
    @api recordId;
    @track tierPercent;

    async connectedCallback() {
        this.tierPercent = await getTierPercent({ tierId: this.recordId });
    }

    get fieldReference() {
        return TIER_PERCENT_FIELD;
    }
}
