trigger AccountTrigger on Account (before insert, before update, before delete, after insert, after update, after delete, after undelete) {
    AccountTriggerHandler.handle(Trigger.operationType, Trigger.new, Trigger.newMap);
}
