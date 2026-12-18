/**
 * Proves the rating rule and the Task-per-Account creation of AccountTrigger,
 * always through DML and on re-queried records.
 */
@IsTest
private class AccountTriggerHandlerTest {
    private static final Integer BULK_SIZE = 200;
    private static final Decimal THRESHOLD = 1000000;
    private static final Decimal BELOW_THRESHOLD = 999999;
    private static final Decimal ABOVE_THRESHOLD = 1000001;
    private static final String TASK_SUBJECT = 'Task created in a future Method';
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
        insert accounts;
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
        update accounts;
        Test.stopTest();

        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual('Hot', saved.get(accounts[0].Id).Rating, 'Raising revenue to 1,000,000 must turn Hot');
        Assert.areEqual('Hot', saved.get(accounts[1].Id).Rating, 'Raising revenue above 1,000,000 must turn Hot');
    }

    @IsTest
    static void updateBelowThresholdOrClearedTurnsCold() {
        List<Account> accounts = setupAccounts(HOT_PREFIX, 2);
        assertAllRated('Hot', accounts, 'before the update');
        accounts[0].AnnualRevenue = BELOW_THRESHOLD;
        accounts[1].AnnualRevenue = null;

        Test.startTest();
        update accounts;
        Test.stopTest();

        Map<Id, Account> saved = reload(accounts);
        Assert.areEqual('Cold', saved.get(accounts[0].Id).Rating, 'Lowering revenue below 1,000,000 must turn Cold');
        Assert.areEqual('Cold', saved.get(accounts[1].Id).Rating, 'Clearing revenue must turn Cold');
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
        update toUpdate;
        insert newAccounts;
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
        insert accounts;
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
        update toUpdate;
        Test.stopTest();

        assertAllRated('Hot', coldAccounts, 'after revenue rose above the threshold');
        assertAllRated('Cold', hotAccounts, 'after revenue fell below the threshold');
    }

    @IsTest
    static void bulkInsertCreatesOneTaskPerAccount() {
        List<Account> accounts = buildBulkAccounts('Bulk Task ');

        Test.startTest();
        insert accounts;
        Test.stopTest();

        Set<Id> accountIds = new Map<Id, Account>(accounts).keySet();
        List<Task> tasks = [SELECT WhatId, Subject FROM Task WHERE WhatId IN :accountIds];
        Set<Id> linkedIds = new Set<Id>();
        for (Task t : tasks) {
            linkedIds.add(t.WhatId);
            Assert.areEqual(TASK_SUBJECT, t.Subject, 'Wrong Subject on the Task of Account ' + t.WhatId);
        }
        Assert.areEqual(BULK_SIZE, tasks.size(), '200 Accounts must create exactly 200 Tasks');
        Assert.areEqual(BULK_SIZE, linkedIds.size(), 'Each Account must have its own Task');
    }

    @IsTest
    static void taskFailureDoesNotBlockOthers() {
        Account survivor = new Account(Name = 'Survivor', AnnualRevenue = BELOW_THRESHOLD);
        Account removed = new Account(Name = 'Removed', AnnualRevenue = BELOW_THRESHOLD);

        Test.startTest();
        // The removed Account comes first, so its failure precedes the valid Task.
        insert new List<Account>{ removed, survivor };
        // The future method runs at stopTest, when this Account no longer exists.
        delete removed;
        Test.stopTest();

        Set<Id> accountIds = new Set<Id>{ survivor.Id, removed.Id };
        List<Task> tasks = [SELECT WhatId, Subject FROM Task WHERE WhatId IN :accountIds];
        Assert.areEqual(1, tasks.size(), 'Only the surviving Account must have a Task');
        Assert.areEqual(survivor.Id, tasks[0].WhatId, 'The Task must belong to the surviving Account');
        Assert.areEqual(TASK_SUBJECT, tasks[0].Subject, 'The surviving Account must have the follow-up Task');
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
        insert acc;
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
