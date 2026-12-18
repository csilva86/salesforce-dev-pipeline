// expect: TRG-LOGIC
trigger FatTrigger on Contact (before insert) {
    Set<Id> ids = new Set<Id>();
    for (Contact c : Trigger.new) {
        ids.add(c.AccountId);
    }
    Map<Id, Account> accs = new Map<Id, Account>([SELECT Id, Name FROM Account WHERE Id IN :ids WITH USER_MODE]);
}
