/**
 * Proves where AccountTrigger gets the revenue bands from: it follows replaced
 * bands, leaves Rating alone without bands, makes no query, and works for a
 * user without access to the custom metadata type.
 */
@IsTest
private class AccountTriggerRatingBandsTest {
    private static final Integer SETUP_SIZE = 5;
    private static final Decimal THRESHOLD = 1000000;
    private static final Decimal BELOW_THRESHOLD = 999999;
    private static final Decimal ABOVE_THRESHOLD = 1000001;
    private static final String COLD_PREFIX = 'Setup Cold ';

    @TestSetup
    static void createAccounts() {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < SETUP_SIZE; i++) {
            accounts.add(new Account(Name = COLD_PREFIX + i, AnnualRevenue = BELOW_THRESHOLD));
        }
        insertAccounts(accounts);
    }

    @IsTest
    static void replacedBandsDecideRatingOnInsertAndUpdate() {
        AccountRatingBands.bands = new List<Account_Rating_Band__mdt>{
            newBand('Cold', 0, 3),
            newBand('Warm', 500000, 2),
            newBand('Hot', 2000000, 1)
        };
        // 500,000 to 1,999,999.99 has another Rating in the configured bands.
        List<Decimal> revenues = new List<Decimal>{ 499999.99, 500000, THRESHOLD, 1999999.99, 2000000 };
        List<String> ratings = new List<String>{ 'Cold', 'Warm', 'Warm', 'Warm', 'Hot' };
        List<Account> inserted = new List<Account>();
        List<Account> updated = setupAccounts(revenues.size());
        for (Integer i = 0; i < revenues.size(); i++) {
            inserted.add(new Account(Name = 'Replaced Bands ' + i, AnnualRevenue = revenues[i]));
            updated[i].AnnualRevenue = revenues[i];
        }

        Test.startTest();
        insertAccounts(inserted);
        updateAccounts(updated);
        Test.stopTest();

        Map<Id, Account> savedInserts = reload(inserted);
        Map<Id, Account> savedUpdates = reload(updated);
        for (Integer i = 0; i < revenues.size(); i++) {
            Assert.areEqual(
                ratings[i],
                savedInserts.get(inserted[i].Id).Rating,
                'Wrong Rating on insert with replaced bands for revenue ' + revenues[i]
            );
            Assert.areEqual(
                ratings[i],
                savedUpdates.get(updated[i].Id).Rating,
                'Wrong Rating on update with replaced bands for revenue ' + revenues[i]
            );
        }
    }

    @IsTest
    static void noBandsKeepsRatingOnInsertAndUpdate() {
        AccountRatingBands.bands = new List<Account_Rating_Band__mdt>();
        // Every Rating differs from the one the configured bands would give.
        List<Account> inserted = new List<Account>{
            new Account(Name = 'No Bands Hot', AnnualRevenue = BELOW_THRESHOLD, Rating = 'Hot'),
            new Account(Name = 'No Bands Warm', AnnualRevenue = ABOVE_THRESHOLD, Rating = 'Warm'),
            new Account(Name = 'No Bands Blank', AnnualRevenue = ABOVE_THRESHOLD)
        };
        List<Account> updated = setupAccounts(3);
        updated[0].Rating = 'Hot';
        updated[1].Rating = null;
        // Only revenue changes here, so the Cold Rating of the setup must stay.
        updated[2].AnnualRevenue = ABOVE_THRESHOLD;

        Test.startTest();
        insertAccounts(inserted);
        updateAccounts(updated);
        Test.stopTest();

        Map<Id, Account> savedInserts = reload(inserted);
        Assert.areEqual(3, savedInserts.size(), 'The inserts must succeed without bands');
        Assert.areEqual('Hot', savedInserts.get(inserted[0].Id).Rating, 'Hot set on insert must stay');
        Assert.areEqual('Warm', savedInserts.get(inserted[1].Id).Rating, 'Warm set on insert must stay');
        Assert.isNull(savedInserts.get(inserted[2].Id).Rating, 'A blank Rating must stay blank on insert');
        Map<Id, Account> savedUpdates = reload(updated);
        Assert.areEqual('Hot', savedUpdates.get(updated[0].Id).Rating, 'Hot set on update must stay');
        Assert.isNull(savedUpdates.get(updated[1].Id).Rating, 'A Rating cleared on update must stay blank');
        Assert.areEqual(
            ABOVE_THRESHOLD,
            savedUpdates.get(updated[2].Id).AnnualRevenue,
            'The revenue must be updated without bands'
        );
        Assert.areEqual('Cold', savedUpdates.get(updated[2].Id).Rating, 'An untouched Rating must stay');
    }

    @IsTest
    static void ratingLogicMakesNoQueryFor200Accounts() {
        // Even positions are below the threshold, odd ones above.
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < 100; i++) {
            accounts.add(new Account(Name = 'In Memory Low ' + i, AnnualRevenue = BELOW_THRESHOLD));
            accounts.add(new Account(Name = 'In Memory High ' + i, AnnualRevenue = ABOVE_THRESHOLD));
        }
        Assert.areEqual(200, accounts.size(), 'The call must cover 200 Accounts');

        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        AccountTriggerHandler.setRating(accounts);
        Integer queriesMade = Limits.getQueries() - queriesBefore;
        Test.stopTest();

        Assert.areEqual(0, queriesMade, 'Rating 200 Accounts must make no SOQL query');
        for (Integer i = 0; i < accounts.size(); i++) {
            String expected = Math.mod(i, 2) == 0 ? 'Cold' : 'Hot';
            Assert.areEqual(expected, accounts[i].Rating, 'Wrong Rating in memory for Account ' + i);
        }

        // Queries on custom metadata may not count in the limits, so the source is checked too.
        List<ApexClass> classes = [
            SELECT Name, Body
            FROM ApexClass
            WHERE Name IN ('AccountTriggerHandler', 'AccountRatingBands') AND NamespacePrefix = NULL
        ];
        Assert.areEqual(2, classes.size(), 'The source of the rating logic must be readable');
        for (ApexClass found : classes) {
            Assert.isFalse(
                Pattern.compile('(?i)\\[\\s*SELECT\\b|\\bDatabase\\s*\\.').matcher(found.Body).find(),
                found.Name + ' must have no SOQL query'
            );
        }
    }

    @IsTest
    static void standardUserWithoutBandAccessGetsRating() {
        User standardUser = createStandardUser();
        assertNoBandAccess(standardUser);
        Account raised = new Account(Name = 'Standard User Raised', AnnualRevenue = BELOW_THRESHOLD);
        Account lowered = new Account(Name = 'Standard User Lowered', AnnualRevenue = THRESHOLD);
        List<Account> accounts = new List<Account>{ raised, lowered };
        Map<Id, Account> afterInsert;

        Test.startTest();
        System.runAs(standardUser) {
            insertAccounts(accounts);
            afterInsert = reload(accounts);
            raised.AnnualRevenue = THRESHOLD;
            lowered.AnnualRevenue = BELOW_THRESHOLD;
            updateAccounts(accounts);
        }
        Test.stopTest();

        Assert.areEqual('Cold', afterInsert.get(raised.Id).Rating, 'The user must get Cold on insert');
        Assert.areEqual('Hot', afterInsert.get(lowered.Id).Rating, 'The user must get Hot on insert');
        Map<Id, Account> afterUpdate = reload(accounts);
        Assert.areEqual('Hot', afterUpdate.get(raised.Id).Rating, 'The user must get Hot on update');
        Assert.areEqual('Cold', afterUpdate.get(lowered.Id).Rating, 'The user must get Cold on update');
    }

    /**
     * Creates an active Standard User without a role or extra permission sets.
     * System.runAs keeps the setup record apart from the Accounts, which avoids
     * the mixed DML error.
     * @return The inserted user
     */
    private static User createStandardUser() {
        User newUser = new User(
            FirstName = 'Trigger',
            LastName = 'Tester',
            Alias = 'trigtest',
            Email = 'account.trigger@example.com',
            Username = 'account.trigger.' + UserInfo.getOrganizationId() + '.' + System.currentTimeMillis() + '@example.com',
            ProfileId = [SELECT Id FROM Profile WHERE Name = 'Standard User'].Id,
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            TimeZoneSidKey = 'America/New_York'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert newUser;
        }
        return newUser;
    }

    /**
     * Checks that nothing assigned to a user, profile included, gives access to
     * the custom metadata type of the bands.
     * @param assignee User to check
     */
    private static void assertNoBandAccess(User assignee) {
        Set<Id> permissionSetIds = new Set<Id>();
        for (PermissionSetAssignment assignment : [
            SELECT PermissionSetId, PermissionSet.PermissionsCustomizeApplication
            FROM PermissionSetAssignment
            WHERE AssigneeId = :assignee.Id
        ]) {
            permissionSetIds.add(assignment.PermissionSetId);
            Assert.isFalse(
                assignment.PermissionSet.PermissionsCustomizeApplication,
                'This test needs a user without Customize Application'
            );
        }
        Assert.isFalse(permissionSetIds.isEmpty(), 'The permission set of the profile must be found');

        List<EntityDefinition> bandTypes = [
            SELECT DurableId
            FROM EntityDefinition
            WHERE QualifiedApiName = 'Account_Rating_Band__mdt'
        ];
        Assert.areEqual(1, bandTypes.size(), 'The custom metadata type of the bands must be found');
        Id bandTypeId = Id.valueOf(bandTypes[0].DurableId);
        List<SetupEntityAccess> access = [
            SELECT Id
            FROM SetupEntityAccess
            WHERE ParentId IN :permissionSetIds AND SetupEntityId = :bandTypeId
        ];
        Assert.areEqual(0, access.size(), 'This test needs a user without access to Account_Rating_Band__mdt');
    }

    private static Account_Rating_Band__mdt newBand(String rating, Decimal minimum, Integer sortOrder) {
        return new Account_Rating_Band__mdt(
            Rating__c = rating,
            Min_Annual_Revenue__c = minimum,
            Sort_Order__c = sortOrder
        );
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

    private static List<Account> setupAccounts(Integer howMany) {
        String pattern = COLD_PREFIX + '%';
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
}
