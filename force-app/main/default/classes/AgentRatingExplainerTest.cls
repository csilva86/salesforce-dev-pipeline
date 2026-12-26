/**
 * Proves that AgentRatingExplainer explains the Rating of an account from the
 * bands in Account_Rating_Band__mdt, in user mode and without changing data.
 * AccountTrigger may overwrite the Rating of saved accounts, so Ratings that
 * break the rule are proved on accounts in memory.
 */
@IsTest
private class AgentRatingExplainerTest {
    private static final Integer BULK_SIZE = 200;
    private static final Integer BULK_ACCOUNT_COUNT = 40;
    private static final Integer FIRST_HOT_BULK_ACCOUNT = 20;
    private static final Decimal HOT_MINIMUM = 1000000;
    private static final Decimal COLD_MINIMUM = 0;
    private static final Decimal JUST_BELOW_HOT = 999999.99;
    private static final String AT_THRESHOLD = 'At Threshold';
    private static final String JUST_BELOW = 'Just Below';
    private static final String NO_REVENUE = 'No Revenue';

    @TestSetup
    static void createAccounts() {
        // Kept small (43 accounts): an org may have an Account trigger that makes one
        // future call per inserted account, and a transaction allows only 50.
        List<Account> accounts = new List<Account>{
            new Account(Name = AT_THRESHOLD, AnnualRevenue = HOT_MINIMUM, Rating = 'Hot'),
            new Account(Name = JUST_BELOW, AnnualRevenue = JUST_BELOW_HOT, Rating = 'Cold'),
            new Account(Name = NO_REVENUE, Rating = 'Cold')
        };
        for (Integer i = 0; i < BULK_ACCOUNT_COUNT; i++) {
            accounts.add(
                new Account(Name = 'Bulk ' + String.valueOf(i).leftPad(2, '0'), AnnualRevenue = bulkRevenue(i))
            );
        }
        insertAccounts(accounts);
    }

    @IsTest
    static void bandTypeAndRecordsExist() {
        Schema.DescribeFieldResult rating = Account_Rating_Band__mdt.Rating__c.getDescribe();
        Schema.DescribeFieldResult minimum = Account_Rating_Band__mdt.Min_Annual_Revenue__c.getDescribe();
        Schema.DescribeFieldResult sortOrder = Account_Rating_Band__mdt.Sort_Order__c.getDescribe();
        Assert.areEqual(Schema.DisplayType.STRING, rating.getType(), 'Rating__c must be text');
        Assert.areEqual(Schema.DisplayType.DOUBLE, minimum.getType(), 'Min_Annual_Revenue__c must be a number');
        Assert.areEqual(Schema.DisplayType.DOUBLE, sortOrder.getType(), 'Sort_Order__c must be a number');

        Map<String, Account_Rating_Band__mdt> bandsByName = Account_Rating_Band__mdt.getAll();
        Assert.areEqual(
            new Set<String>{ 'Hot', 'Cold' },
            bandsByName.keySet(),
            'Hot and Cold must be the only two band records'
        );
        Account_Rating_Band__mdt hot = bandsByName.get('Hot');
        Account_Rating_Band__mdt cold = bandsByName.get('Cold');
        Assert.areEqual('Hot', hot.Rating__c, 'The Hot record must expect the Hot Rating');
        Assert.areEqual(HOT_MINIMUM, hot.Min_Annual_Revenue__c, 'The Hot band must start at 1,000,000');
        Assert.areEqual('Cold', cold.Rating__c, 'The Cold record must expect the Cold Rating');
        Assert.areEqual(COLD_MINIMUM, cold.Min_Annual_Revenue__c, 'The Cold band must start at 0');
        Assert.isTrue(hot.Sort_Order__c < cold.Sort_Order__c, 'Hot must be sorted before Cold');
    }

    @IsTest
    static void revenueAtThresholdExpectsHot() {
        Id accountId = findAccount(AT_THRESHOLD).Id;

        Test.startTest();
        AgentRatingExplainer.Response res = explainOne(accountId);
        Test.stopTest();

        Assert.isTrue(res.found, 'The account must be found');
        Assert.areEqual(HOT_MINIMUM, res.annualRevenue, 'The stored revenue must be returned');
        Assert.areEqual('Hot', res.expectedRating, 'The minimum of a band is inclusive');
        Assert.areEqual(HOT_MINIMUM, res.bandMinimumRevenue, 'The minimum of the Hot band must be returned');
    }

    @IsTest
    static void revenueJustBelowThresholdExpectsCold() {
        Id accountId = findAccount(JUST_BELOW).Id;

        Test.startTest();
        AgentRatingExplainer.Response res = explainOne(accountId);
        Test.stopTest();

        Assert.isTrue(res.found, 'The account must be found');
        Assert.areEqual(JUST_BELOW_HOT, res.annualRevenue, 'The revenue must be returned with its cents');
        Assert.areEqual('Cold', res.expectedRating, 'One cent below the Hot minimum is still Cold');
        Assert.areEqual(COLD_MINIMUM, res.bandMinimumRevenue, 'The minimum of the Cold band must be returned');
    }

    @IsTest
    static void blankRevenueExpectsColdAndSaysBlank() {
        Id accountId = findAccount(NO_REVENUE).Id;

        Test.startTest();
        AgentRatingExplainer.Response res = explainOne(accountId);
        Test.stopTest();

        Assert.isTrue(res.found, 'The account must be found');
        Assert.isNull(res.annualRevenue, 'Blank revenue must stay blank, not become zero');
        Assert.areEqual('Cold', res.expectedRating, 'Blank revenue belongs to the lowest band');
        Assert.areEqual(COLD_MINIMUM, res.bandMinimumRevenue, 'The minimum of the lowest band must be returned');
        assertCompleteSentence(res, 'blank');
    }

    @IsTest
    static void matchesRuleComparesCurrentAndExpected() {
        Account stored = findAccount(AT_THRESHOLD);

        Test.startTest();
        assertComparison(new Account(AnnualRevenue = HOT_MINIMUM, Rating = 'Hot'), 'Hot', true);
        assertComparison(new Account(AnnualRevenue = COLD_MINIMUM, Rating = 'Cold'), 'Cold', true);
        assertComparison(new Account(AnnualRevenue = HOT_MINIMUM, Rating = 'Cold'), 'Hot', false);
        assertComparison(new Account(AnnualRevenue = COLD_MINIMUM, Rating = 'Hot'), 'Cold', false);
        assertComparison(new Account(AnnualRevenue = HOT_MINIMUM, Rating = 'Warm'), 'Hot', false);
        assertComparison(new Account(AnnualRevenue = COLD_MINIMUM, Rating = 'Warm'), 'Cold', false);
        assertComparison(new Account(AnnualRevenue = HOT_MINIMUM), 'Hot', false);
        assertComparison(new Account(AnnualRevenue = COLD_MINIMUM), 'Cold', false);
        AgentRatingExplainer.Response saved = explainOne(stored.Id);
        Test.stopTest();

        Assert.areEqual(stored.Rating, saved.currentRating, 'The stored Rating must be returned');
        Assert.areEqual(
            stored.Rating == 'Hot',
            saved.matchesRule,
            'For a saved account the stored Rating must be compared with Hot'
        );
    }

    @IsTest
    static void explanationIsOneCompleteSentence() {
        Test.startTest();
        AgentRatingExplainer.Response matching = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = 2500000.50, Rating = 'Hot')
        );
        AgentRatingExplainer.Response different = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = JUST_BELOW_HOT, Rating = 'Hot')
        );
        AgentRatingExplainer.Response blank = AgentRatingExplainer.explainAccount(new Account());
        Test.stopTest();

        Assert.areEqual('Hot', matching.expectedRating, 'The first sentence must be about the Hot band');
        assertCompleteSentence(matching, matching.annualRevenue.format());
        Assert.areEqual('Cold', different.expectedRating, 'The second sentence must be about the Cold band');
        assertCompleteSentence(different, different.annualRevenue.format());
        Assert.areEqual('Cold', blank.expectedRating, 'The third sentence must be about the lowest band');
        assertCompleteSentence(blank, 'blank');
    }

    @IsTest
    static void thresholdsComeFromMetadata() {
        Id accountId = findAccount(AT_THRESHOLD).Id;
        AgentRatingExplainer.bands = new List<Account_Rating_Band__mdt>{
            newBand('Silver', 500, 2),
            newBand('Gold', 2000000, 1),
            newBand('Bronze', 10, 3)
        };

        Test.startTest();
        AgentRatingExplainer.Response saved = explainOne(accountId);
        AgentRatingExplainer.Response below = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = 499.99)
        );
        AgentRatingExplainer.Response highest = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = 2000000)
        );
        AgentRatingExplainer.Response blank = AgentRatingExplainer.explainAccount(new Account());
        Test.stopTest();

        Assert.areEqual('Silver', saved.expectedRating, '1,000,000 must follow the replaced bands');
        Assert.areEqual(500, saved.bandMinimumRevenue, 'The minimum must be the one of the replaced band');
        Assert.areEqual('Bronze', below.expectedRating, 'Revenue below 500 must fall in the band from 10');
        Assert.areEqual('Gold', highest.expectedRating, 'Revenue of 2,000,000 must reach the highest band');
        Assert.areEqual('Bronze', blank.expectedRating, 'Blank revenue must use the lowest replaced band');

        String source = loadSourceWithoutComments();
        Assert.isFalse(
            Pattern.compile('\\d{3,}').matcher(source).find(),
            'The class must not hardcode a revenue threshold'
        );
        Assert.isFalse(
            Pattern.compile('(?i)\\b(Hot|Cold)\\b').matcher(source).find(),
            'The class must not hardcode the Rating of a band'
        );
    }

    @IsTest
    static void unreadableOrUnknownAccountIsNotFound() {
        Assert.areEqual(
            'None',
            [SELECT DefaultAccountAccess FROM Organization].DefaultAccountAccess,
            'This test needs the Account organization-wide default to be Private'
        );
        Id privateId = findAccount(AT_THRESHOLD).Id;
        Account owned = new Account(Name = 'Owned By User', AnnualRevenue = HOT_MINIMUM, Rating = 'Hot');
        List<AgentRatingExplainer.Response> asStandardUser;

        Test.startTest();
        System.runAs(createUser('Standard User')) {
            insertAccounts(new List<Account>{ owned });
            asStandardUser = AgentRatingExplainer.explain(
                new List<AgentRatingExplainer.Request>{
                    newRequest(privateId),
                    newRequest(unknownAccountId(1)),
                    newRequest(owned.Id)
                }
            );
        }
        AgentRatingExplainer.Response asAdmin = explainOne(privateId);
        Test.stopTest();

        Assert.areEqual(3, asStandardUser.size(), 'Each request must get a response');
        assertNotFound(asStandardUser[0]);
        assertNotFound(asStandardUser[1]);
        Assert.isTrue(asStandardUser[2].found, 'The user must get the account they own');
        Assert.areEqual('Hot', asStandardUser[2].expectedRating, 'The bands must work for a standard user');
        Assert.isTrue(asAdmin.found, 'An administrator finds the account, so sharing is what hides it');
    }

    @IsTest
    static void userWithoutAccountAccessGetsNotFound() {
        Id accountId = findAccount(AT_THRESHOLD).Id;
        Boolean canReadAccounts;
        AgentRatingExplainer.Response res;

        Test.startTest();
        System.runAs(createUser('Minimum Access - Salesforce')) {
            canReadAccounts = Schema.sObjectType.Account.isAccessible();
            res = explainOne(accountId);
        }
        Test.stopTest();

        Assert.isFalse(canReadAccounts, 'This test needs a user without access to the Account object');
        assertNotFound(res);
    }

    @IsTest
    static void queryIsInUserModeAndNoDmlRuns() {
        String source = loadSourceWithoutComments();
        Matcher queryMatcher = Pattern.compile('(?is)\\[\\s*SELECT\\b[^\\]]*\\]').matcher(source);
        Assert.isTrue(queryMatcher.find(), 'The class must have a static SOQL query');
        String query = queryMatcher.group();
        Assert.isFalse(queryMatcher.find(), 'The class must have only one static SOQL query');
        Assert.isTrue(
            Pattern.compile('(?i)\\bWITH\\s+USER_MODE\\b').matcher(query).find(),
            'The query must use WITH USER_MODE: ' + query
        );
        Assert.isTrue(
            Pattern.compile('(?i)\\bWHERE\\s+Id\\s+IN\\s*:\\s*\\w+\\s+WITH\\b').matcher(query).find(),
            'The only filter must be a bind variable: ' + query
        );
        Assert.isFalse(query.contains('\''), 'The query must have no literal text: ' + query);
        Assert.isFalse(
            Pattern.compile('(?i)\\b(Database|Search)\\s*\\.').matcher(source).find(),
            'The class must not run dynamic SOQL, SOSL or Database DML'
        );
        Assert.isFalse(
            Pattern.compile('(?i)\\b(insert|update|upsert|delete|undelete|merge)\\s+\\w').matcher(source).find(),
            'The class must not have a DML statement'
        );
        Id accountId = findAccount(AT_THRESHOLD).Id;

        Test.startTest();
        Integer dmlBefore = Limits.getDmlStatements();
        AgentRatingExplainer.Response res = explainOne(accountId);
        Integer dmlUsed = Limits.getDmlStatements() - dmlBefore;
        Test.stopTest();

        Assert.isTrue(res.found, 'The account must be read, so that the whole action has run');
        Assert.areEqual(0, dmlUsed, 'The action must perform no DML');
    }

    @IsTest
    static void bulkRequestsUseOneQuery() {
        List<Account> accounts = [SELECT Id FROM Account WHERE Name LIKE 'Bulk %' ORDER BY Name];
        Assert.areEqual(BULK_ACCOUNT_COUNT, accounts.size(), 'The setup must have inserted the bulk accounts');
        // The real accounts come first; the other Ids do not exist.
        List<AgentRatingExplainer.Request> requests = new List<AgentRatingExplainer.Request>();
        for (Account acc : accounts) {
            requests.add(newRequest(acc.Id));
        }
        for (Integer i = BULK_ACCOUNT_COUNT; i < BULK_SIZE; i++) {
            requests.add(newRequest(unknownAccountId(i)));
        }

        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        List<AgentRatingExplainer.Response> responses = AgentRatingExplainer.explain(requests);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Test.stopTest();

        Assert.areEqual(1, queriesUsed, 'All requests must share a single query');
        Assert.areEqual(200, responses.size(), 'Each of the 200 requests must get a response');
        for (Integer i = 0; i < BULK_ACCOUNT_COUNT; i++) {
            Assert.areEqual(
                bulkRevenue(i),
                responses[i].annualRevenue,
                'Response ' + i + ' must be about the account of its own request'
            );
            Assert.areEqual(
                i < FIRST_HOT_BULK_ACCOUNT ? 'Cold' : 'Hot',
                responses[i].expectedRating,
                'Response ' + i + ' must have the Rating of its own revenue'
            );
        }
        for (Integer i = BULK_ACCOUNT_COUNT; i < BULK_SIZE; i++) {
            assertNotFound(responses[i]);
        }
    }

    @IsTest
    static void mixedRequestsKeepTheirPositions() {
        Id hotId = findAccount(AT_THRESHOLD).Id;
        Id coldId = findAccount(JUST_BELOW).Id;

        Test.startTest();
        List<AgentRatingExplainer.Response> responses = AgentRatingExplainer.explain(
            new List<AgentRatingExplainer.Request>{
                newRequest(hotId),
                null,
                newRequest(coldId),
                newRequest(null),
                newRequest(hotId)
            }
        );
        Integer queriesBefore = Limits.getQueries();
        AgentRatingExplainer.Response blankOnly = explainOne(null);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Test.stopTest();

        Assert.areEqual(5, responses.size(), 'Each request must get a response, repeated Ids included');
        Assert.areEqual(HOT_MINIMUM, responses[0].annualRevenue, 'Response 0 must be about the first account');
        assertNotFound(responses[1]);
        Assert.areEqual(JUST_BELOW_HOT, responses[2].annualRevenue, 'Response 2 must be about the second account');
        assertNotFound(responses[3]);
        Assert.areEqual(HOT_MINIMUM, responses[4].annualRevenue, 'Response 4 repeats the first account');
        assertNotFound(blankOnly);
        Assert.areEqual(0, queriesUsed, 'No query may run when no request has an Id');
    }

    @IsTest
    static void negativeRevenueUsesLowestBand() {
        Test.startTest();
        AgentRatingExplainer.Response res = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = -500, Rating = 'Cold')
        );
        Test.stopTest();

        Assert.areEqual('Cold', res.expectedRating, 'Revenue below every minimum belongs to the lowest band');
        Assert.areEqual(COLD_MINIMUM, res.bandMinimumRevenue, 'The minimum of the lowest band must be returned');
        Assert.isTrue(
            res.explanation.containsIgnoreCase('below the minimum'),
            'The sentence must not claim that the revenue reaches the minimum: ' + res.explanation
        );
        assertCompleteSentence(res, res.annualRevenue.format());
    }

    @IsTest
    static void equalMinimumsUseLowerSortOrder() {
        Account_Rating_Band__mdt first = newBand('First', 100, 1);
        Account_Rating_Band__mdt second = newBand('Second', 100, 2);
        Account acc = new Account(AnnualRevenue = 100);

        Test.startTest();
        AgentRatingExplainer.bands = new List<Account_Rating_Band__mdt>{ first, second };
        AgentRatingExplainer.Response inOrder = AgentRatingExplainer.explainAccount(acc);
        AgentRatingExplainer.bands = new List<Account_Rating_Band__mdt>{ second, first };
        AgentRatingExplainer.Response reversed = AgentRatingExplainer.explainAccount(acc);
        Test.stopTest();

        Assert.areEqual('First', inOrder.expectedRating, 'The lower sort order must win a tie');
        Assert.areEqual('First', reversed.expectedRating, 'The order of the records must not decide a tie');
    }

    @IsTest
    static void noBandsIsExplained() {
        AgentRatingExplainer.bands = new List<Account_Rating_Band__mdt>();

        Test.startTest();
        AgentRatingExplainer.Response res = AgentRatingExplainer.explainAccount(
            new Account(AnnualRevenue = HOT_MINIMUM, Rating = 'Hot')
        );
        Test.stopTest();

        Assert.isTrue(res.found, 'The account exists even when no bands do');
        Assert.areEqual('Hot', res.currentRating, 'The current Rating must still be returned');
        Assert.isNull(res.expectedRating, 'No Rating can be expected without bands');
        Assert.isNull(res.bandMinimumRevenue, 'There is no minimum without bands');
        Assert.isNull(res.matchesRule, 'Nothing can be compared without bands');
        Assert.isTrue(
            res.explanation.containsIgnoreCase('no rating bands are configured'),
            'The sentence must say why there is no expected Rating: ' + res.explanation
        );
    }

    @IsTest
    static void invocableAnnotationsAreDescribed() {
        String source = loadSourceWithoutComments();

        List<String> describedKinds = new List<String>();
        // Quoted texts are consumed whole, so a parenthesis inside one does not end the annotation.
        Matcher annotation = Pattern.compile(
                '(?i)@Invocable(Method|Variable)\\s*\\(((?:[^\')]++|\'(?:[^\'\\\\]++|\\\\.)*+\')*+)\\)'
            )
            .matcher(source);
        while (annotation.find()) {
            describedKinds.add(annotation.group(1).toLowerCase());
            String attributes = annotation.group(2);
            Assert.isTrue(hasText(attributes, 'label'), 'The label must not be empty: ' + annotation.group());
            Assert.isTrue(
                hasText(attributes, 'description'),
                'The description must not be empty: ' + annotation.group()
            );
        }

        describedKinds.sort();
        Assert.areEqual(
            'method' + ',variable'.repeat(8),
            String.join(describedKinds, ','),
            'The one invocable method, the one input and the seven outputs must be described'
        );
        Assert.areEqual(
            source.toLowerCase().countMatches('@invocable'),
            describedKinds.size(),
            'Every invocable annotation must have attributes'
        );
    }

    /**
     * Inserts accounts even when a duplicate rule of the org would warn.
     * @param accounts Accounts to insert
     */
    private static void insertAccounts(List<Account> accounts) {
        Database.DMLOptions options = new Database.DMLOptions();
        options.DuplicateRuleHeader.allowSave = true;
        options.optAllOrNone = true;
        Database.insert(accounts, options);
    }

    /**
     * Creates an active user without a role. Call it at most once per test
     * method: the org may have a single free license.
     * @param profileName Profile of the user
     * @return The inserted user
     */
    private static User createUser(String profileName) {
        User newUser = new User(
            FirstName = 'Rating',
            LastName = 'Tester',
            Alias = 'ratetest',
            Email = 'agent.rating@example.com',
            Username = 'agent.rating.' + UserInfo.getOrganizationId() + '.' + System.currentTimeMillis() + '@example.com',
            ProfileId = [SELECT Id FROM Profile WHERE Name = :profileName].Id,
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            TimeZoneSidKey = 'America/New_York'
        );
        insert newUser;
        return newUser;
    }

    /**
     * Reads an account of the setup.
     * @param accountName Name of the account
     * @return The account with its stored Rating
     */
    private static Account findAccount(String accountName) {
        return [SELECT Id, Rating FROM Account WHERE Name = :accountName];
    }

    /**
     * Sets the revenue of a bulk account: different for each one, and at the
     * Hot minimum from position FIRST_HOT_BULK_ACCOUNT on.
     * @param index Position of the account
     * @return The annual revenue
     */
    private static Decimal bulkRevenue(Integer index) {
        return HOT_MINIMUM + (index - FIRST_HOT_BULK_ACCOUNT) * 1000;
    }

    /**
     * Builds a valid Account Id that no record has.
     * @param index Number that makes the Id unique; greater than zero
     * @return The Id
     */
    private static Id unknownAccountId(Integer index) {
        String keyPrefix = Account.SObjectType.getDescribe(SObjectDescribeOptions.DEFERRED).getKeyPrefix();
        return Id.valueOf(keyPrefix + String.valueOf(index).leftPad(12, '0'));
    }

    /**
     * Builds a band in memory.
     * @param rating Rating of the band
     * @param minimum Minimum annual revenue of the band
     * @param sortOrder Sort order of the band
     * @return The band
     */
    private static Account_Rating_Band__mdt newBand(String rating, Decimal minimum, Integer sortOrder) {
        return new Account_Rating_Band__mdt(
            Rating__c = rating,
            Min_Annual_Revenue__c = minimum,
            Sort_Order__c = sortOrder
        );
    }

    /**
     * Builds a request.
     * @param accountId Account to explain; may be null
     * @return The request
     */
    private static AgentRatingExplainer.Request newRequest(Id accountId) {
        AgentRatingExplainer.Request req = new AgentRatingExplainer.Request();
        req.accountId = accountId;
        return req;
    }

    /**
     * Calls the action with one request.
     * @param accountId Account to explain; may be null
     * @return The only response
     */
    private static AgentRatingExplainer.Response explainOne(Id accountId) {
        List<AgentRatingExplainer.Response> responses = AgentRatingExplainer.explain(
            new List<AgentRatingExplainer.Request>{ newRequest(accountId) }
        );
        Assert.areEqual(1, responses.size(), 'One request must get one response');
        return responses[0];
    }

    /**
     * Checks that a response says the account was not found and reveals nothing.
     * @param res Response to check
     */
    private static void assertNotFound(AgentRatingExplainer.Response res) {
        Assert.areEqual(false, res.found, 'The account must be reported as not found');
        Assert.isNull(res.currentRating, 'The current Rating must be empty');
        Assert.isNull(res.annualRevenue, 'The revenue must be empty');
        Assert.isNull(res.expectedRating, 'The expected Rating must be empty');
        Assert.isNull(res.bandMinimumRevenue, 'The band minimum must be empty');
        Assert.isNull(res.matchesRule, 'There is nothing to compare');
        Assert.isTrue(
            res.explanation.containsIgnoreCase('not found or is not accessible'),
            'The message must say the account was not found or is not accessible: ' + res.explanation
        );
    }

    /**
     * Explains an account in memory and checks the comparison of its Ratings.
     * @param acc Account with AnnualRevenue and Rating
     * @param expectedRating Rating its band must expect
     * @param matches Whether the two Ratings must match
     */
    private static void assertComparison(Account acc, String expectedRating, Boolean matches) {
        AgentRatingExplainer.Response res = AgentRatingExplainer.explainAccount(acc);
        String currentText = acc.Rating == null ? 'blank' : acc.Rating;

        Assert.areEqual(acc.Rating, res.currentRating, 'The current Rating must be returned unchanged');
        Assert.areEqual(expectedRating, res.expectedRating, 'The band must decide the expected Rating');
        Assert.areEqual(matches, res.matchesRule, 'Wrong comparison of ' + currentText + ' with ' + expectedRating);
        Assert.isTrue(
            res.explanation.contains('current Rating is ' + currentText),
            'The sentence must name the current Rating: ' + res.explanation
        );
        Assert.isTrue(
            res.explanation.contains('expected Rating of ' + expectedRating),
            'The sentence must name the expected Rating: ' + res.explanation
        );
        Assert.areEqual(
            !matches,
            res.explanation.contains('does not match'),
            'The sentence must agree with matchesRule: ' + res.explanation
        );
    }

    /**
     * Checks that an explanation is one sentence with the revenue, the minimum
     * of the band and the expected Rating.
     * @param res Response to check
     * @param revenueText Revenue as the sentence must show it
     */
    private static void assertCompleteSentence(AgentRatingExplainer.Response res, String revenueText) {
        Assert.isTrue(
            Pattern.matches('(?:(?![.!?]\\s)[^\\r\\n])+\\.', res.explanation),
            'The explanation must be exactly one sentence: ' + res.explanation
        );
        Assert.isTrue(
            res.explanation.contains('annual revenue of the account is ' + revenueText),
            'The sentence must have the revenue ' + revenueText + ': ' + res.explanation
        );
        Assert.isTrue(
            res.explanation.contains('minimum of ' + res.bandMinimumRevenue.format()),
            'The sentence must have the minimum of the band: ' + res.explanation
        );
        Assert.isTrue(
            res.explanation.contains('expected Rating of ' + res.expectedRating),
            'The sentence must have the expected Rating: ' + res.explanation
        );
    }

    /**
     * Reads the source of the class under test, because Apex has no describe for
     * invocable annotations or for the access mode of a query.
     * @return The source with comments removed
     */
    private static String loadSourceWithoutComments() {
        List<ApexClass> found = [
            SELECT Body
            FROM ApexClass
            WHERE Name = 'AgentRatingExplainer' AND NamespacePrefix = NULL
        ];
        Assert.areEqual(1, found.size(), 'The source of AgentRatingExplainer must be readable');
        Assert.isTrue(String.isNotBlank(found[0].Body), 'The source of AgentRatingExplainer must not be empty');
        return found[0].Body.replaceAll('(?s)/\\*.*?\\*/', ' ').replaceAll('//[^\\n]*', ' ');
    }

    /**
     * Checks whether an annotation attribute is a literal with at least one visible character.
     * @param attributes Text between the parentheses of the annotation
     * @param attributeName Attribute to look for, such as label
     * @return True when the attribute is present and not blank
     */
    private static Boolean hasText(String attributes, String attributeName) {
        return Pattern.compile('(?i)\\b' + attributeName + '\\s*=\\s*\'\\s*[^\\s\']').matcher(attributes).find();
    }
}
