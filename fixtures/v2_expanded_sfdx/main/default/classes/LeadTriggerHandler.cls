// Synthetic v2 handler with deliberate Phase 1A targets:
// without sharing, a SOQL query inside the record loop, and no
// recursion guard. The remediation and security use cases quote
// these exact lines.
public without sharing class LeadTriggerHandler {

    public static void beforeInsert(List<Lead> newLeads) {
        for (Lead lead : newLeads) {
            List<Contact> contacts = [
                SELECT Id, Email
                FROM Contact
                WHERE AccountId = :lead.Company
            ];
            if (!contacts.isEmpty()) {
                lead.Lead_Score__c = 80;
            }
        }
    }

    public static Decimal getTierPercent(Id tierId) {
        Discount_Tier__c tier = [
            SELECT Tier_Percent__c
            FROM Discount_Tier__c
            WHERE Id = :tierId
            WITH USER_MODE
            LIMIT 1
        ];
        return tier.Tier_Percent__c;
    }
}
