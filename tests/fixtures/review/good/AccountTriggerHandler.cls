/**
 * Routes Account trigger events to services.
 */
public with sharing class AccountTriggerHandler {
    /**
     * Collects the accounts whose revenue changed and rates them.
     * @param records Trigger.new
     * @param oldMap Trigger.oldMap
     * @param op the trigger operation
     */
    public static void handle(List<Account> records, Map<Id, Account> oldMap, System.TriggerOperation op) {
        Set<Id> ids = new Set<Id>();
        for (Account a : records) {
            if (op == System.TriggerOperation.AFTER_INSERT || oldMap.get(a.Id).AnnualRevenue != a.AnnualRevenue) {
                ids.add(a.Id);
            }
        }
        if (!ids.isEmpty() && !System.isFuture() && !System.isBatch()) {
            AccountRatingService.rate(ids);
        }
    }
}
