// Synthetic v2 entry point. Delegates to a handler that deliberately
// runs without sharing and queries inside the record loop.
trigger LeadTrigger on Lead (before insert) {
    LeadTriggerHandler.beforeInsert(Trigger.new);
}
