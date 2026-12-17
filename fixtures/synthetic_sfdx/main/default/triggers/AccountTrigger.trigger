// S5 clean control entry point. Delegates to a bulkified handler with a
// static recursion guard and a single SOQL query outside any loop.
trigger AccountTrigger on Account (before insert, before update) {
    AccountTriggerHandler.handle(Trigger.newMap);
}