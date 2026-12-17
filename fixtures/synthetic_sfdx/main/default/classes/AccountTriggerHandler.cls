// S5 clean control handler.
// Bulkified design: a static recursion guard, one SOQL query scoped by
// the incoming key set, USER_MODE enforcement, and no loop statements.
public with sharing class AccountTriggerHandler {

    private static Boolean hasRun = false;

    public static void handle(Map<Id, Account> newMap) {
        if (hasRun) {
            return;
        }
        hasRun = true;

        Set<Id> accountIds = newMap.keySet();
        Map<Id, Account> existing = new Map<Id, Account>(
            [
                SELECT Id, Health_Status__c
                FROM Account
                WHERE Id IN :accountIds
                WITH USER_MODE
            ]
        );
        System.debug(existing.size());
    }
}