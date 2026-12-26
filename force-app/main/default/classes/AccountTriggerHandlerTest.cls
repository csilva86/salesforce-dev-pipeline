/**
 * Proves the rating rule of AccountTrigger, through DML and on re-queried
 * records, and that saving an Account creates no Task and makes no future call.
 */
@IsTest
private class AccountTriggerHandlerTest {
    private static final Integer BULK_SIZE = 200;
    private static final Decimal THRESHOLD = 1000000;
    private static final Decimal BELOW_THRESHOLD = 999999;
    private static final Decimal ABOVE_THRESHOLD = 1000001;
    private static final String COLD_PREFIX = 'Setup Cold ';
    private static final String HOT_PREFIX = 'Setup Hot ';

    @TestSetup
    static void createAccounts() {
        // Half of the Accounts start below the threshold and half above it.
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < BULK_SIZE / 2; i++) {
            accounts.add(new Account(Name = COLD_PREFIX + i, AnnualRevenue = BELOW_THRESHOLD));
            accounts.add(new Account(Name = HOT_PREFIX + i, AnnualRevenue = ABOVE_THRESHOLD));
        }
        insertAccounts(accounts);
    }

    @IsTest
    static void insertAtThresholdIsHot() {
        Test.startTest();
        Account saved = insertAndReload(new Account(Name = 'At Threshold', AnnualRevenue = THRESHOLD));
        Test.stopTest();

        Assert.areEqual('Hot', saved.Rating, 'Revenue of exactly 1,000,000 must be Hot');
    }

    @IsTest
    static void insertAboveThresholdIsHot() {
        Test.startTest();
        Account saved = insertAndReload(new Account(Name = 'Above Threshold', AnnualRevenue = ABOVE_THRESHOLD));
        Test.stopTest();

        Assert.areEqual('Hot', saved.Rating, 'Revenue above 1,000,000 must be Hot');
    }

    @IsTest
    static void insertJustBelowThresholdIsCold() {
        Test.startTest();
        Account saved = insertAndReload(new Account(Name = 'Just Below Threshold', AnnualRevenue = BELOW_THRESHOLD));
        Test.stopTest();

        Assert.areEqual('Cold', saved.Rating, 'Revenue of 999,999 must be Cold');
    }

    @IsTest
    static void insertWithCentsBelowThresholdIsCold() {
        Test.startTest();
        Account saved = insertAndReload(new Account(Name = 'Cents Below Threshold', AnnualRevenue = 999999.99));
        Test.stopTest();

        Assert.areEqual(999999.99, saved.AnnualRevenue, 'Revenue of 999,999.99 must be stored as entered');
        Assert.areEqual('Cold', saved.Rating, 'Revenue of 999,999.99 must be Cold, without rounding up');
    }

    @IsTest
    static void insertWithoutRevenueIsCold() {
        Test.startTest();
        Account saved = insertAndReload(new Account(Name = 'No Revenue'));
        Test.stopTest();

        Assert.isNull(saved.AnnualRevenue, 'The Account must have no revenue for this case');
        Assert.areEqual('Cold', saved.Rating, 'An Account without revenue must be Cold');
    }

    @IsTest
    static void updateToThresholdOrAboveTurnsHot() {
        List<Account> accounts = setupAccounts(COLD_PREFIX, 2);
        assertAllRated('Cold', accounts, 'before the update');
        accounts[0].AnnualRevenue = THRESHOLD;
        accounts[1].AnnualRevenue = ABOVE_THRESHOLD;

        Test.startTest();
        updateAccounts(accounts);
        Test.stopTest();

        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual('Hot', saved.get(accounts[0].Id).Rating, 'Raising revenue to 1,000,000 must turn Hot');
        Assert.areEqual('Hot', saved.get(accounts[1].Id).Rating, 'Raising revenue above 1,000,000 must turn Hot');
    }

    @IsTest
    static void updateBelowThresholdOrClearedTurnsCold() {
        List<Account> accounts = setupAccounts(HOT_PREFIX, 3);
        assertAllRated('Hot', accounts, 'before the update');
        accounts[0].AnnualRevenue = BELOW_THRESHOLD;
        accounts[1].AnnualRevenue = null;
        accounts[2].AnnualRevenue = 999999.99;

        Test.startTest();
        updateAccounts(accounts);
        Test.stopTest();

        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual('Cold', saved.get(accounts[0].Id).Rating, 'Lowering revenue below 1,000,000 must turn Cold');
        Assert.areEqual('Cold', saved.get(accounts[1].Id).Rating, 'Clearing revenue must turn Cold');
        Assert.areEqual('Cold', saved.get(accounts[2].Id).Rating, 'Lowering revenue to 999,999.99 must turn Cold');
    }

    @IsTest
    static void manualRatingIsReplacedOnSave() {
        List<Account> coldAccounts = setupAccounts(COLD_PREFIX, 2);
        List<Account> hotAccounts = setupAccounts(HOT_PREFIX, 2);
        // Only Rating changes: the rule must run even when revenue does not.
        coldAccounts[0].Rating = 'Hot';
        coldAccounts[1].Rating = 'Warm';
        hotAccounts[0].Rating = 'Cold';
        hotAccounts[1].Rating = 'Warm';
        List<Account> toUpdate = new List<Account>(coldAccounts);
        toUpdate.addAll(hotAccounts);
        List<Account> newAccounts = new List<Account>{
            new Account(Name = 'Manual Warm Low', AnnualRevenue = BELOW_THRESHOLD, Rating = 'Warm'),
            new Account(Name = 'Manual Cold High', AnnualRevenue = ABOVE_THRESHOLD, Rating = 'Cold')
        };

        Test.startTest();
        updateAccounts(toUpdate);
        insertAccounts(newAccounts);
        Test.stopTest();

        assertAllRated('Cold', coldAccounts, 'after Hot and Warm were set by hand on low revenue');
        assertAllRated('Hot', hotAccounts, 'after Cold and Warm were set by hand on high revenue');
        Map<Id, Account> saved = reload(newAccounts);
        Assert.areEqual('Cold', saved.get(newAccounts[0].Id).Rating, 'Warm set on insert must be replaced by Cold');
        Assert.areEqual('Hot', saved.get(newAccounts[1].Id).Rating, 'Cold set on insert must be replaced by Hot');
    }

    @IsTest
    static void bulkInsertSetsRating() {
        List<Account> accounts = buildBulkAccounts('Bulk Rating ');

        Test.startTest();
        insertAccounts(accounts);
        Test.stopTest();

        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual(BULK_SIZE, saved.size(), 'All 200 Accounts must be saved');
        for (Integer i = 0; i < accounts.size(); i++) {
            String expected = Math.mod(i, 2) == 0 ? 'Cold' : 'Hot';
            Assert.areEqual(expected, saved.get(accounts[i].Id).Rating, 'Wrong Rating for inserted Account ' + i);
        }
    }

    @IsTest
    static void bulkUpdateCrossingThresholdSetsRating() {
        List<Account> coldAccounts = setupAccounts(COLD_PREFIX, BULK_SIZE / 2);
        List<Account> hotAccounts = setupAccounts(HOT_PREFIX, BULK_SIZE / 2);
        assertAllRated('Cold', coldAccounts, 'before the bulk update');
        assertAllRated('Hot', hotAccounts, 'before the bulk update');
        for (Account acc : coldAccounts) {
            acc.AnnualRevenue = ABOVE_THRESHOLD;
        }
        for (Account acc : hotAccounts) {
            acc.AnnualRevenue = BELOW_THRESHOLD;
        }
        List<Account> toUpdate = new List<Account>(coldAccounts);
        toUpdate.addAll(hotAccounts);
        Assert.areEqual(BULK_SIZE, toUpdate.size(), 'The update must cover 200 Accounts');

        Test.startTest();
        updateAccounts(toUpdate);
        Test.stopTest();

        assertAllRated('Hot', coldAccounts, 'after revenue rose above the threshold');
        assertAllRated('Cold', hotAccounts, 'after revenue fell below the threshold');
    }

    @IsTest
    static void negativeRevenueIsColdOnInsertAndUpdate() {
        Account changed = setupAccounts(HOT_PREFIX, 1)[0];
        Assert.areEqual('Hot', changed.Rating, 'The Account must be Hot before the update');
        changed.AnnualRevenue = -500;

        Test.startTest();
        Account inserted = insertAndReload(new Account(Name = 'Negative Revenue', AnnualRevenue = -0.01));
        updateAccounts(new List<Account>{ changed });
        Test.stopTest();

        Account updated = reload(new List<Account>{ changed }).get(changed.Id);
        Assert.areEqual(-0.01, inserted.AnnualRevenue, 'The negative revenue must be stored on insert');
        Assert.areEqual('Cold', inserted.Rating, 'Negative revenue must be Cold on insert');
        Assert.areEqual(-500, updated.AnnualRevenue, 'The negative revenue must be stored on update');
        Assert.areEqual('Cold', updated.Rating, 'Negative revenue must turn Cold on update');
    }

    @IsTest
    static void insertCreatesNoTask() {
        Account acc = new Account(Name = 'No Task', AnnualRevenue = BELOW_THRESHOLD);

        Test.startTest();
        insertAccounts(new List<Account>{ acc });
        Test.stopTest();

        // Asynchronous work has finished here, so a Task created by it would be found.
        Assert.isNotNull(acc.Id, 'The Account must be saved');
        Assert.areEqual(0, findTasks(new List<Account>{ acc }).size(), 'A new Account must have no Task');
    }

    @IsTest
    static void bulkInsertCreatesNoTaskOrFutureCall() {
        List<Account> accounts = buildBulkAccounts('Bulk No Task ');

        Test.startTest();
        Integer futureCallsBefore = Limits.getFutureCalls();
        insertAccounts(accounts);
        Integer futureCallsMade = Limits.getFutureCalls() - futureCallsBefore;
        Test.stopTest();

        Assert.areEqual(BULK_SIZE, reload(accounts).size(), 'All 200 Accounts must be saved');
        Assert.areEqual(0, futureCallsMade, 'Inserting Accounts must make no future call');
        Assert.areEqual(0, findTasks(accounts).size(), 'Inserting 200 Accounts must create no Task');
    }

    @IsTest
    static void bulkUpdateCreatesNoTaskOrFutureCall() {
        List<Account> accounts = setupAccounts(COLD_PREFIX, BULK_SIZE / 2);
        accounts.addAll(setupAccounts(HOT_PREFIX, BULK_SIZE / 2));
        Assert.areEqual(BULK_SIZE, accounts.size(), 'The update must cover 200 Accounts');
        for (Account acc : accounts) {
            acc.AnnualRevenue = THRESHOLD;
        }

        Test.startTest();
        Integer futureCallsBefore = Limits.getFutureCalls();
        updateAccounts(accounts);
        Integer futureCallsMade = Limits.getFutureCalls() - futureCallsBefore;
        Test.stopTest();

        for (Account acc : reload(accounts).values()) {
            Assert.areEqual(THRESHOLD, acc.AnnualRevenue, 'The update must be saved on Account ' + acc.Id);
        }
        Assert.areEqual(0, futureCallsMade, 'Updating Accounts must make no future call');
        Assert.areEqual(0, findTasks(accounts).size(), 'Updating 200 Accounts must create no Task');
    }

    @IsTest
    static void sourceHasNoTaskCreationOrFuture() {
        List<ApexTrigger> triggers = [
            SELECT Body
            FROM ApexTrigger
            WHERE Name = 'AccountTrigger' AND NamespacePrefix = NULL
        ];
        List<ApexClass> classes = [
            SELECT Body
            FROM ApexClass
            WHERE Name = 'AccountTriggerHandler' AND NamespacePrefix = NULL
        ];

        Assert.areEqual(1, triggers.size(), 'The source of AccountTrigger must be readable');
        Assert.areEqual(1, classes.size(), 'The source of AccountTriggerHandler must be readable');
        assertNoTaskOrFuture('AccountTrigger', triggers[0].Body);
        assertNoTaskOrFuture('AccountTriggerHandler', classes[0].Body);
    }

    @IsTest
    static void followupActionLeavesOnlyItsTask() {
        Account acc = new Account(Name = 'Follow-up Only', AnnualRevenue = BELOW_THRESHOLD);
        AgentCreateFollowupTask.Request req = new AgentCreateFollowupTask.Request();
        req.subject = 'Call about renewal';
        req.confirmed = true;

        Test.startTest();
        insertAccounts(new List<Account>{ acc });
        req.accountId = acc.Id;
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ req }
        );
        Test.stopTest();

        Assert.areEqual(1, responses.size(), 'One request must get one response');
        Assert.areEqual(true, responses[0].success, 'The action must succeed: ' + responses[0].message);
        // Counted after stopTest, so a Task created asynchronously would be found.
        List<Task> tasks = findTasks(new List<Account>{ acc });
        Assert.areEqual(1, tasks.size(), 'The Account must have only the Task of the action');
        Assert.areEqual(responses[0].taskId, tasks[0].Id, 'The only Task must be the one the action returned');
    }

    /**
     * Checks that a source has no trace of the removed Task creation, comments
     * included.
     * @param name Name of the trigger or class, for the messages
     * @param source Its source
     */
    private static void assertNoTaskOrFuture(String name, String source) {
        Assert.isTrue(String.isNotBlank(source), 'The source of ' + name + ' must not be empty');
        // 'Task' also matches names such as createTasks, TASK_SUBJECT and FutureTaskCreator.
        for (String forbidden : new List<String>{ 'FutureTaskCreator', '@future', 'Task' }) {
            Assert.isFalse(source.containsIgnoreCase(forbidden), name + ' must not contain ' + forbidden);
        }
    }

    /**
     * Inserts Accounts even when a duplicate rule of the org would warn.
     * @param accounts Accounts to insert
     */
    private static void insertAccounts(List<Account> accounts) {
        Database.insert(accounts, allowDuplicates());
    }

    /**
     * Updates Accounts even when a duplicate rule of the org would warn.
     * @param accounts Accounts to update
     */
    private static void updateAccounts(List<Account> accounts) {
        Database.update(accounts, allowDuplicates());
    }

    private static Database.DMLOptions allowDuplicates() {
        Database.DMLOptions options = new Database.DMLOptions();
        options.DuplicateRuleHeader.allowSave = true;
        options.optAllOrNone = true;
        return options;
    }

    private static List<Task> findTasks(List<Account> accounts) {
        Set<Id> accountIds = new Map<Id, Account>(accounts).keySet();
        return [SELECT Id FROM Task WHERE WhatId IN :accountIds];
    }

    /**
     * Builds 200 unsaved Accounts: even positions below the threshold, odd
     * ones above.
     * @param namePrefix Start of each Account name; the position is appended
     * @return The unsaved Accounts
     */
    private static List<Account> buildBulkAccounts(String namePrefix) {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < BULK_SIZE; i++) {
            Decimal revenue = Math.mod(i, 2) == 0 ? BELOW_THRESHOLD : ABOVE_THRESHOLD;
            accounts.add(new Account(Name = namePrefix + i, AnnualRevenue = revenue));
        }
        return accounts;
    }

    private static Account insertAndReload(Account acc) {
        insertAccounts(new List<Account>{ acc });
        return [SELECT AnnualRevenue, Rating FROM Account WHERE Id = :acc.Id];
    }

    private static List<Account> setupAccounts(String namePrefix, Integer howMany) {
        String pattern = namePrefix + '%';
        List<Account> accounts = [
            SELECT AnnualRevenue, Rating
            FROM Account
            WHERE Name LIKE :pattern
            ORDER BY Name
            LIMIT :howMany
        ];
        Assert.areEqual(howMany, accounts.size(), 'Missing setup Accounts named ' + pattern);
        return accounts;
    }

    private static Map<Id, Account> reload(List<Account> accounts) {
        return new Map<Id, Account>([SELECT AnnualRevenue, Rating FROM Account WHERE Id IN :accounts]);
    }

    private static void assertAllRated(String expected, List<Account> accounts, String context) {
        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual(accounts.size(), saved.size(), 'Every Account must be found ' + context);
        for (Account acc : saved.values()) {
            Assert.areEqual(expected, acc.Rating, 'Wrong Rating ' + context + ' for Account ' + acc.Id);
        }
    }
}
