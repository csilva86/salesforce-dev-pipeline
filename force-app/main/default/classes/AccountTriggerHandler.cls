/**
 * Logic for AccountTrigger: rates Accounts by annual revenue and creates a
 * follow-up Task for each new Account.
 */
public with sharing class AccountTriggerHandler {
    private static final Decimal HOT_REVENUE_THRESHOLD = 1000000;
    private static final String RATING_HOT = 'Hot';
    private static final String RATING_COLD = 'Cold';
    private static final String TASK_SUBJECT = 'Task created in a future Method';

    /**
     * Routes an AccountTrigger event to its logic. Operations without logic
     * (after update, delete, undelete) do nothing.
     * @param operation The trigger event (Trigger.operationType)
     * @param newAccounts Trigger.new; null in delete events
     * @param newAccountsById Trigger.newMap; null in before insert and delete events
     */
    public static void handle(
        TriggerOperation operation,
        List<Account> newAccounts,
        Map<Id, Account> newAccountsById
    ) {
        switch on operation {
            when BEFORE_INSERT, BEFORE_UPDATE {
                setRating(newAccounts);
            }
            when AFTER_INSERT {
                createTasks(newAccountsById.keySet());
            }
            when else {
                return;
            }
        }
    }

    /**
     * Sets Rating from AnnualRevenue: Hot at or above the threshold, otherwise
     * Cold (including when there is no revenue). Any Rating set by hand is
     * replaced. Call it from a before trigger: it changes the records in
     * memory only.
     * @param accounts Accounts being inserted or updated (Trigger.new)
     */
    public static void setRating(List<Account> accounts) {
        for (Account acc : accounts) {
            Boolean isHot = acc.AnnualRevenue != null && acc.AnnualRevenue >= HOT_REVENUE_THRESHOLD;
            acc.Rating = isHot ? RATING_HOT : RATING_COLD;
        }
    }

    /**
     * Creates one Task per Account, asynchronously and with a single DML. A
     * Task that fails is logged and does not stop the others.
     * @param accountIds Ids of the Accounts that receive a Task
     */
    @future
    public static void createTasks(Set<Id> accountIds) {
        List<Task> tasks = new List<Task>();
        for (Id accountId : accountIds) {
            tasks.add(new Task(WhatId = accountId, Subject = TASK_SUBJECT));
        }

        List<Database.SaveResult> results = Database.insert(tasks, false, AccessLevel.USER_MODE);
        for (Integer i = 0; i < results.size(); i++) {
            if (!results[i].isSuccess()) {
                System.debug(
                    LoggingLevel.ERROR,
                    'Task not created for Account ' + tasks[i].WhatId + ': ' + results[i].getErrors()
                );
            }
        }
    }
}
