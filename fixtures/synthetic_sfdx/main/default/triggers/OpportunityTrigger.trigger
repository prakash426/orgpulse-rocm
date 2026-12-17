// S2 ground truth entry point and S3/S4 refire target.
// Fires again whenever the sync flow, the legacy workflow field update,
// or a roll-up recalculation resaves the parent Opportunity.
trigger OpportunityTrigger on Opportunity (after update) {
    OpportunityTriggerHandler.onAfterUpdate(Trigger.new, Trigger.oldMap);
}