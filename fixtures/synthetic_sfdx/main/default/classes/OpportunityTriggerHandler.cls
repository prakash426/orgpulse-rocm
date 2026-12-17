// S2 ground truth handler.
// Intentional defects for fixture detection: a SOQL query inside the
// record loop (unbulkified) and no recursion guard, so a flow or workflow
// write that refires the trigger re-enters this handler unchecked.
public with sharing class OpportunityTriggerHandler {

    public static void onAfterUpdate(
        List<Opportunity> newList,
        Map<Id, Opportunity> oldMap
    ) {
        for (Opportunity opp : newList) {
            if (opp.Sync_Status__c != oldMap.get(opp.Id).Sync_Status__c) {
                List<Account> relatedAccounts = [
                    SELECT Id, Name
                    FROM Account
                    WHERE Id = :opp.AccountId
                ];
                System.debug(relatedAccounts);
            }
        }
    }
}