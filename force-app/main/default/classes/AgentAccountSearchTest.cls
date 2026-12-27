/**
 * Proves that AgentAccountSearch finds accounts by name in user mode, with at
 * most 5 results per request and one query per transaction. The data is valid
 * with or without AccountTrigger, which rates accounts by annual revenue.
 */
@IsTest
private class AgentAccountSearchTest {
    private static final Integer BULK_SIZE = 200;
    private static final Integer BULK_ACCOUNT_COUNT = 20;
    private static final String NO_MATCH_MESSAGE = 'No account was found';
    private static final String TOO_SHORT_MESSAGE = 'at least 2 characters';
    private static final String TOO_BROAD_MESSAGE = 'too broad';
    private static final String MORE_MATCHES_MESSAGE = 'more matches';

    @TestSetup
    static void createAccounts() {
        // Kept small (42 accounts): an org may have an Account trigger that makes one
        // future call per inserted account, and a transaction allows only 50.
        // Inserted out of name order, so that only the query can order them.
        List<Account> accounts = new List<Account>{
            new Account(Name = 'Zeta Acme Labs', Industry = 'Retail', AnnualRevenue = 2000000, Rating = 'Hot'),
            new Account(Name = 'ACME Corp', Industry = 'Technology', AnnualRevenue = 5000000, Rating = 'Hot'),
            new Account(Name = 'Beta acme', Industry = 'Energy', AnnualRevenue = 500000, Rating = 'Cold'),
            new Account(Name = 'Qx Boundary'),
            new Account(Name = 'Harbor Hidden'),
            new Account(Name = 'Disc 100% Cotton'),
            new Account(Name = 'Disc 100 Percent'),
            new Account(Name = 'Disc A_B Store'),
            new Account(Name = 'Disc AXB Store'),
            new Account(Name = 'Disc C\\D Store'),
            new Account(Name = 'Disc CD Store'),
            new Account(Name = 'Overflow 6'),
            new Account(Name = 'Overflow 5'),
            new Account(Name = 'Overflow 4'),
            new Account(Name = 'Overflow 3'),
            new Account(Name = 'Overflow 2'),
            new Account(Name = 'Overflow 1'),
            new Account(Name = 'Fivefold 5'),
            new Account(Name = 'Fivefold 4'),
            new Account(Name = 'Fivefold 3'),
            new Account(Name = 'Fivefold 2'),
            new Account(Name = 'Fivefold 1')
        };
        for (Integer i = 0; i < BULK_ACCOUNT_COUNT; i++) {
            accounts.add(new Account(Name = bulkAccountName(i)));
        }
        insertAccounts(accounts);
    }

    @IsTest
    static void returnsMatchesOrderedWithAllFields() {
        String ownerName = [SELECT Name FROM User WHERE Id = :UserInfo.getUserId()].Name;
        List<String> acmeNames = new List<String>{ 'ACME Corp', 'Beta acme', 'Zeta Acme Labs' };
        List<Account> inserted = [SELECT Id, Name FROM Account WHERE Name IN :acmeNames ORDER BY Name];
        Assert.areEqual(acmeNames, namesOf(inserted), 'The setup must have inserted the three accounts');

        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Acme');
        Test.stopTest();

        Assert.areEqual(
            acmeNames,
            namesOf(res.accounts),
            'Every name containing the text, in any case, must be returned in name order'
        );
        assertDetails(
            new Account(Id = inserted[0].Id, Industry = 'Technology', AnnualRevenue = 5000000, Rating = 'Hot'),
            res.accounts[0],
            ownerName
        );
        assertDetails(
            new Account(Id = inserted[1].Id, Industry = 'Energy', AnnualRevenue = 500000, Rating = 'Cold'),
            res.accounts[1],
            ownerName
        );
        assertDetails(
            new Account(Id = inserted[2].Id, Industry = 'Retail', AnnualRevenue = 2000000, Rating = 'Hot'),
            res.accounts[2],
            ownerName
        );
        Assert.isFalse(res.hasMoreMatches, 'Three matches are all returned, so there are no more');
        Assert.isTrue(res.message.contains('ACME Corp'), 'The message must name the accounts: ' + res.message);
        Assert.isTrue(res.message.contains(ownerName), 'The message must name the owner: ' + res.message);
    }

    @IsTest
    static void returnsFiveAndSaysThereAreMore() {
        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Overflow');
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Overflow 1', 'Overflow 2', 'Overflow 3', 'Overflow 4', 'Overflow 5' },
            namesOf(res.accounts),
            'Only the first 5 of the 6 matches must be returned'
        );
        Assert.isTrue(res.hasMoreMatches, 'The sixth match must be reported');
        Assert.isTrue(
            res.message.containsIgnoreCase(MORE_MATCHES_MESSAGE),
            'The message must say there are more matches: ' + res.message
        );
    }

    @IsTest
    static void exactlyFiveMatchesAreComplete() {
        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Fivefold');
        Test.stopTest();

        Assert.areEqual(5, res.accounts.size(), 'All 5 matches must be returned');
        Assert.isFalse(res.hasMoreMatches, 'There is no sixth match to report');
        Assert.isFalse(
            res.message.containsIgnoreCase(MORE_MATCHES_MESSAGE),
            'The message must not announce matches that do not exist: ' + res.message
        );
    }

    @IsTest
    static void noMatchReturnsMessage() {
        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Nonexistent Company');
        Test.stopTest();

        Assert.isNotNull(res.accounts, 'The account list must be empty, not null');
        Assert.areEqual(0, res.accounts.size(), 'No account contains the text');
        Assert.isFalse(res.hasMoreMatches, 'No match means no more matches');
        Assert.isTrue(
            res.message.containsIgnoreCase(NO_MATCH_MESSAGE),
            'The message must say no account was found: ' + res.message
        );
    }

    @IsTest
    static void blankOrShortTextRunsNoQuery() {
        List<AgentAccountSearch.Request> requests = new List<AgentAccountSearch.Request>{
            null,
            newRequest(null),
            newRequest(''),
            newRequest('   '),
            newRequest('a'),
            newRequest('  a  ')
        };

        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        List<AgentAccountSearch.Response> responses = AgentAccountSearch.search(requests);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Test.stopTest();

        Assert.areEqual(0, queriesUsed, 'No query may run when every text is too short');
        Assert.areEqual(requests.size(), responses.size(), 'Each request must get a response');
        for (Integer i = 0; i < responses.size(); i++) {
            Assert.isNotNull(responses[i].accounts, 'The list must be empty, not null, for request ' + i);
            Assert.areEqual(0, responses[i].accounts.size(), 'No account may be returned for request ' + i);
            Assert.isFalse(responses[i].hasMoreMatches, 'Nothing was searched for request ' + i);
            Assert.isTrue(
                responses[i].message.containsIgnoreCase(TOO_SHORT_MESSAGE),
                'The message must ask for at least 2 characters for request ' + i + ': ' + responses[i].message
            );
        }
    }

    @IsTest
    static void twoCharactersAfterTrimmingAreEnough() {
        Test.startTest();
        AgentAccountSearch.Response res = searchOne('  qx  ');
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Qx Boundary' },
            namesOf(res.accounts),
            'A text with exactly 2 characters after trimming must be searched'
        );
    }

    @IsTest
    static void wildcardsAreMatchedLiterally() {
        List<AgentAccountSearch.Request> literalRequests = new List<AgentAccountSearch.Request>{
            newRequest('100%'),
            newRequest('A_B'),
            newRequest('C\\D')
        };
        List<AgentAccountSearch.Request> wildcardOnlyRequests = new List<AgentAccountSearch.Request>{
            newRequest('%%'),
            newRequest('__')
        };

        Test.startTest();
        List<AgentAccountSearch.Response> literals = AgentAccountSearch.search(literalRequests);
        Integer rowsBefore = Limits.getQueryRows();
        List<AgentAccountSearch.Response> wildcardsOnly = AgentAccountSearch.search(wildcardOnlyRequests);
        Integer rowsRead = Limits.getQueryRows() - rowsBefore;
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Disc 100% Cotton' },
            namesOf(literals[0].accounts),
            '% must match only a percent sign'
        );
        Assert.areEqual(
            new List<String>{ 'Disc A_B Store' },
            namesOf(literals[1].accounts),
            '_ must match only an underscore'
        );
        Assert.areEqual(
            new List<String>{ 'Disc C\\D Store' },
            namesOf(literals[2].accounts),
            'A backslash must match only a backslash'
        );
        Assert.areEqual(0, wildcardsOnly[0].accounts.size(), 'No name contains two percent signs');
        Assert.areEqual(0, wildcardsOnly[1].accounts.size(), 'No name contains two underscores');
        Assert.areEqual(0, rowsRead, 'The query itself must treat % and _ as literals, so it reads no rows');
    }

    @IsTest
    static void standardUserDoesNotSeePrivateAccounts() {
        Assert.areEqual(
            'None',
            [SELECT DefaultAccountAccess FROM Organization].DefaultAccountAccess,
            'This test needs the Account organization-wide default to be Private'
        );
        User standardUser = createStandardUser();
        AgentAccountSearch.Response asStandardUser;

        Test.startTest();
        System.runAs(standardUser) {
            insertAccounts(new List<Account>{ new Account(Name = 'Harbor Owned') });
            asStandardUser = searchOne('Harbor');
        }
        AgentAccountSearch.Response asAdmin = searchOne('Harbor');
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Harbor Owned' },
            namesOf(asStandardUser.accounts),
            'The user must get the account they own and not the private one of another user'
        );
        Assert.isFalse(
            asStandardUser.message.contains('Harbor Hidden'),
            'The message must not reveal the private account: ' + asStandardUser.message
        );
        Assert.areEqual(
            new List<String>{ 'Harbor Hidden', 'Harbor Owned' },
            namesOf(asAdmin.accounts),
            'An administrator gets both, so sharing is what hides the account from the standard user'
        );
    }

    @IsTest
    static void queryIsStaticAndInUserMode() {
        String source = loadSourceWithoutComments();

        Matcher queryMatcher = Pattern.compile('(?is)\\[\\s*SELECT\\b[^\\]]*\\]').matcher(source);
        Assert.isTrue(queryMatcher.find(), 'The class must have a static SOQL query');
        String query = queryMatcher.group();
        Assert.isFalse(queryMatcher.find(), 'The class must have only one static SOQL query');
        Assert.isTrue(
            Pattern.compile('(?is).*\\bWITH\\s+USER_MODE\\b.*').matcher(query).matches(),
            'The query must use WITH USER_MODE: ' + query
        );
        Assert.isTrue(
            Pattern.compile('(?is).*\\bName\\s+LIKE\\s*:.*').matcher(query).matches(),
            'The name filter must use a bind variable: ' + query
        );
        Assert.isFalse(query.contains('\''), 'The query must have no literal text: ' + query);
        Assert.isFalse(
            Pattern.compile('(?i)\\b(Database\\s*\\.\\s*(query|countQuery|getQueryLocator|getCursor)|Search\\s*\\.\\s*(query|find))')
                .matcher(source)
                .find(),
            'The class must not run dynamic SOQL or SOSL'
        );

        Test.startTest();
        AgentAccountSearch.Response res = searchOne('zz\' OR Name LIKE \'%');
        Test.stopTest();

        Assert.areEqual(0, res.accounts.size(), 'Quotes in the text must not change the query');
        Assert.isTrue(
            res.message.containsIgnoreCase(NO_MATCH_MESSAGE),
            'Text with quotes is an ordinary search without matches: ' + res.message
        );
    }

    @IsTest
    static void bulkRequestsUseOneQuery() {
        List<AgentAccountSearch.Request> requests = new List<AgentAccountSearch.Request>();
        Set<String> distinctTexts = new Set<String>();
        for (Integer i = 0; i < BULK_SIZE; i++) {
            requests.add(newRequest(bulkSearchText(i)));
            distinctTexts.add(bulkSearchText(i));
        }
        Assert.areEqual(200, distinctTexts.size(), 'The test needs 200 distinct search texts');

        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        List<AgentAccountSearch.Response> responses = AgentAccountSearch.search(requests);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Test.stopTest();

        Assert.areEqual(1, queriesUsed, 'All requests must share a single query');
        Assert.areEqual(200, responses.size(), 'Each of the 200 requests must get a response');
        for (Integer i = 0; i < BULK_SIZE; i++) {
            Assert.areEqual(
                expectedBulkNames(i),
                namesOf(responses[i].accounts),
                'Response ' + i + ' must have only the matches of its own text'
            );
            Assert.isFalse(responses[i].hasMoreMatches, 'Response ' + i + ' has all its matches');
        }
    }

    @IsTest
    static void mixedRequestsKeepTheirPositions() {
        List<String> acmeNames = new List<String>{ 'ACME Corp', 'Beta acme', 'Zeta Acme Labs' };
        List<AgentAccountSearch.Request> requests = new List<AgentAccountSearch.Request>{
            newRequest('Acme'),
            newRequest('a'),
            newRequest(' ACME '),
            newRequest(null),
            newRequest('Overflow')
        };

        Test.startTest();
        List<AgentAccountSearch.Response> responses = AgentAccountSearch.search(requests);
        Test.stopTest();

        Assert.areEqual(5, responses.size(), 'Each request must get a response, repeated texts included');
        Assert.areEqual(acmeNames, namesOf(responses[0].accounts), 'Response 0 must have the Acme accounts');
        Assert.isFalse(responses[0].hasMoreMatches, 'Response 0 has all its matches');
        Assert.areEqual(0, responses[1].accounts.size(), 'Response 1 is for a text that is too short');
        Assert.isTrue(
            responses[1].message.containsIgnoreCase(TOO_SHORT_MESSAGE),
            'Response 1 must ask for at least 2 characters: ' + responses[1].message
        );
        Assert.areEqual(
            acmeNames,
            namesOf(responses[2].accounts),
            'Response 2 repeats the first text in another case and must have the same accounts'
        );
        Assert.isFalse(responses[2].hasMoreMatches, 'Response 2 has all its matches');
        Assert.areEqual(0, responses[3].accounts.size(), 'Response 3 is for a request without text');
        Assert.isTrue(
            responses[3].message.containsIgnoreCase(TOO_SHORT_MESSAGE),
            'Response 3 must ask for at least 2 characters: ' + responses[3].message
        );
        Assert.areEqual(
            new List<String>{ 'Overflow 1', 'Overflow 2', 'Overflow 3', 'Overflow 4', 'Overflow 5' },
            namesOf(responses[4].accounts),
            'Response 4 must have the first 5 Overflow accounts'
        );
        Assert.isTrue(responses[4].hasMoreMatches, 'Response 4 must report the sixth match');
    }

    @IsTest
    static void rowCapIsReportedAsTooBroad() {
        AgentAccountSearch.maxQueryRows = 3;

        Test.startTest();
        List<AgentAccountSearch.Response> responses = AgentAccountSearch.search(
            new List<AgentAccountSearch.Request>{ newRequest('Overflow'), newRequest('Zeta Acme') }
        );
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Overflow 1', 'Overflow 2', 'Overflow 3' },
            namesOf(responses[0].accounts),
            'The matches read before the cap must be returned'
        );
        Assert.areEqual(0, responses[1].accounts.size(), 'The cap was reached before this match was read');
        for (AgentAccountSearch.Response res : responses) {
            Assert.isTrue(
                res.message.containsIgnoreCase(TOO_BROAD_MESSAGE),
                'An incomplete search must say it was too broad: ' + res.message
            );
            Assert.isFalse(
                res.message.containsIgnoreCase(NO_MATCH_MESSAGE),
                'An incomplete search must not claim there is no account: ' + res.message
            );
        }
    }

    @IsTest
    static void defaultRowLimitIsTwoThousand() {
        Assert.areEqual(
            2000,
            AgentAccountSearch.maxQueryRows,
            'The default row limit must be 2,000, to keep bulk calls far from the CPU limit'
        );
    }

    @IsTest
    static void sixthMatchAtRowLimitIsNotTooBroad() {
        AgentAccountSearch.maxQueryRows = 6;

        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Overflow');
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Overflow 1', 'Overflow 2', 'Overflow 3', 'Overflow 4', 'Overflow 5' },
            namesOf(res.accounts),
            'The first 5 of the 6 matches must be returned in name order'
        );
        Assert.isTrue(res.hasMoreMatches, 'The sixth match, read as the last row allowed, must be reported');
        Assert.isTrue(
            res.message.containsIgnoreCase(MORE_MATCHES_MESSAGE),
            'The message must say there are more matches: ' + res.message
        );
        Assert.isFalse(
            res.message.containsIgnoreCase(TOO_BROAD_MESSAGE),
            'A request with a sixth match is answered in full, so it was not too broad: ' + res.message
        );
    }

    @IsTest
    static void fiveMatchesUnderRowLimitAreComplete() {
        AgentAccountSearch.maxQueryRows = 6;

        Test.startTest();
        AgentAccountSearch.Response res = searchOne('Fivefold');
        Test.stopTest();

        Assert.areEqual(
            new List<String>{ 'Fivefold 1', 'Fivefold 2', 'Fivefold 3', 'Fivefold 4', 'Fivefold 5' },
            namesOf(res.accounts),
            'All 5 matches must be returned in name order'
        );
        Assert.isFalse(res.hasMoreMatches, 'There is no sixth match to report');
        Assert.isFalse(
            res.message.containsIgnoreCase(TOO_BROAD_MESSAGE),
            'Five rows are fewer than the limit, so the search is complete: ' + res.message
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
            new List<String>{ 'method', 'variable', 'variable', 'variable', 'variable' },
            describedKinds,
            'The one invocable method, the one input and the three outputs must be described'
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
     * Creates an active user with the Standard User profile and no role.
     * @return The inserted user
     */
    private static User createStandardUser() {
        Id profileId = [SELECT Id FROM Profile WHERE Name = 'Standard User'].Id;
        User standardUser = new User(
            FirstName = 'Search',
            LastName = 'Tester',
            Alias = 'srchtest',
            Email = 'agent.search@example.com',
            Username = 'agent.search.' + UserInfo.getOrganizationId() + '.' + System.currentTimeMillis() + '@example.com',
            ProfileId = profileId,
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            TimeZoneSidKey = 'America/New_York'
        );
        insert standardUser;
        return standardUser;
    }

    private static AgentAccountSearch.Request newRequest(String searchText) {
        AgentAccountSearch.Request req = new AgentAccountSearch.Request();
        req.searchText = searchText;
        return req;
    }

    private static AgentAccountSearch.Response searchOne(String searchText) {
        List<AgentAccountSearch.Response> responses = AgentAccountSearch.search(
            new List<AgentAccountSearch.Request>{ newRequest(searchText) }
        );
        Assert.areEqual(1, responses.size(), 'One request must get one response');
        return responses[0];
    }

    private static List<String> namesOf(List<Account> accounts) {
        List<String> names = new List<String>();
        for (Account acc : accounts) {
            names.add(acc.Name);
        }
        return names;
    }

    /**
     * Checks the details of a returned account.
     * @param expected Account with the expected Id, Industry, AnnualRevenue and Rating
     * @param actual Account returned by the action
     * @param ownerName Expected owner name
     */
    private static void assertDetails(Account expected, Account actual, String ownerName) {
        Assert.areEqual(expected.Id, actual.Id, 'Id must be the one of the inserted ' + actual.Name);
        Assert.areEqual(expected.Industry, actual.Industry, 'Industry must be filled for ' + actual.Name);
        Assert.areEqual(
            expected.AnnualRevenue,
            actual.AnnualRevenue,
            'AnnualRevenue must be filled for ' + actual.Name
        );
        Assert.areEqual(expected.Rating, actual.Rating, 'Rating must be filled for ' + actual.Name);
        Assert.areEqual(ownerName, actual.Owner.Name, 'Owner name must be filled for ' + actual.Name);
    }

    /**
     * Builds the search text of a bulk request, such as q007z. The letters around
     * the padded number keep texts apart when account names join several of them.
     * @param index Position of the request
     * @return The search text
     */
    private static String bulkSearchText(Integer index) {
        return 'q' + String.valueOf(index).leftPad(3, '0') + 'z';
    }

    /**
     * Lists the accounts a bulk request must match: one account for the first
     * 180 requests, two different accounts for the last 20.
     * @param index Position of the request
     * @return The account names, in name order
     */
    private static List<String> expectedBulkNames(Integer index) {
        List<String> names = new List<String>{ bulkAccountName(Math.mod(index, BULK_ACCOUNT_COUNT)) };
        if (index >= BULK_SIZE - BULK_ACCOUNT_COUNT) {
            names.add(bulkAccountName(Math.mod(index + 7, BULK_ACCOUNT_COUNT)));
        }
        names.sort();
        return names;
    }

    /**
     * Builds the name of a bulk account: a numbered prefix that sets the name
     * order, then 11 search texts. Ten are every twentieth text from the position
     * of the account; the last one is shared with the account 7 positions before.
     * @param accountIndex Position of the account
     * @return The account name
     */
    private static String bulkAccountName(Integer accountIndex) {
        String accountName = 'Bulk ' + String.valueOf(accountIndex).leftPad(2, '0') + ' ';
        for (Integer i = accountIndex; i < BULK_SIZE; i += BULK_ACCOUNT_COUNT) {
            accountName += bulkSearchText(i);
        }
        Integer sharedText = BULK_SIZE - BULK_ACCOUNT_COUNT + Math.mod(accountIndex + 13, BULK_ACCOUNT_COUNT);
        return accountName + bulkSearchText(sharedText);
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
            WHERE Name = 'AgentAccountSearch' AND NamespacePrefix = NULL
        ];
        Assert.areEqual(1, found.size(), 'The source of AgentAccountSearch must be readable');
        Assert.isTrue(String.isNotBlank(found[0].Body), 'The source of AgentAccountSearch must not be empty');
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
