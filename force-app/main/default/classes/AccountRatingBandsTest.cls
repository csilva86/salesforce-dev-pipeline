/**
 * Proves how AccountRatingBands chooses a band, that the Rating saved by
 * AccountTrigger is always the one AgentRatingExplainer expects, that neither of
 * them holds the rule itself, and that the outputs and sentences of the agent
 * are exact. Also proves the help texts of the band fields, the configured bands,
 * and that the comments of the Task tests do not describe an old trigger.
 */
@IsTest
private class AccountRatingBandsTest {
    private static final Integer BULK_SIZE = 200;
    private static final String BULK_PREFIX = 'Bands Bulk ';

    @TestSetup
    static void createAccounts() {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < BULK_SIZE; i++) {
            accounts.add(new Account(Name = BULK_PREFIX + i, AnnualRevenue = 1));
        }
        Database.insert(accounts, allowDuplicates());
    }

    @IsTest
    static void findBandUsesHighestMinimumReached() {
        AccountRatingBands.bands = replacedBands();

        Test.startTest();
        Assert.areEqual('Hot', AccountRatingBands.findBand(2000000).Rating__c, 'A minimum is inclusive');
        Assert.areEqual('Warm', AccountRatingBands.findBand(1999999.99).Rating__c, 'One cent less is the band below');
        Assert.areEqual('Warm', AccountRatingBands.findBand(500000).Rating__c, 'The middle minimum is inclusive');
        Assert.areEqual('Cold', AccountRatingBands.findBand(499999.99).Rating__c, 'Below the middle is the lowest band');
        Assert.areEqual('Cold', AccountRatingBands.findBand(99.99).Rating__c, 'Below every minimum is the lowest band');
        Assert.areEqual('Cold', AccountRatingBands.findBand(null).Rating__c, 'Blank revenue is the lowest band');
        Test.stopTest();
    }

    @IsTest
    static void isBelowEveryMinimumComparesWithLowestBand() {
        AccountRatingBands.bands = replacedBands();

        Test.startTest();
        Assert.isTrue(AccountRatingBands.isBelowEveryMinimum(99.99), '99.99 is below the lowest minimum of 100');
        Assert.isFalse(AccountRatingBands.isBelowEveryMinimum(100), 'Revenue at the lowest minimum reaches it');
        Assert.isFalse(AccountRatingBands.isBelowEveryMinimum(500000), 'Revenue in a higher band is not below all');
        Assert.isFalse(AccountRatingBands.isBelowEveryMinimum(null), 'Blank revenue is not below a minimum');
        Test.stopTest();
    }

    @IsTest
    static void noBandsGiveNoBand() {
        AccountRatingBands.bands = new List<Account_Rating_Band__mdt>();

        Test.startTest();
        Assert.isNull(AccountRatingBands.findBand(1000000), 'There is no band to find');
        Assert.isNull(AccountRatingBands.findBand(null), 'There is no band for blank revenue either');
        Assert.isFalse(AccountRatingBands.isBelowEveryMinimum(-1), 'There is no minimum to be below');
        Test.stopTest();
    }

    @IsTest
    static void triggerAndAgentAgreeWithConfiguredBands() {
        List<Decimal> revenues = new List<Decimal>{ 1000000, 999999.99, null, 0, -500, 2500000 };
        List<String> ratings = new List<String>{ 'Hot', 'Cold', 'Cold', 'Cold', 'Cold', 'Hot' };

        Test.startTest();
        List<Account> accounts = insertWithRevenues(revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'Wrong outcome on insert for ' + revenues);

        // Each Account gets the revenue of the next one.
        revenues.add(revenues.remove(0));
        ratings.add(ratings.remove(0));
        updateRevenues(accounts, revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'Wrong outcome on update for ' + revenues);
        Test.stopTest();
    }

    @IsTest
    static void triggerAndAgentAgreeWithReplacedBands() {
        AccountRatingBands.bands = replacedBands();
        // 99.99 and -500 are below every minimum; 1,000,000 is Hot only in the configured bands.
        List<Decimal> revenues = new List<Decimal>{
            2000000, 1999999.99, 1000000, 500000, 499999.99, 100, 99.99, null, -500
        };
        List<String> ratings = new List<String>{
            'Hot', 'Warm', 'Warm', 'Warm', 'Cold', 'Cold', 'Cold', 'Cold', 'Cold'
        };

        Test.startTest();
        List<Account> accounts = insertWithRevenues(revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'Wrong outcome on insert for ' + revenues);

        // Each Account gets the revenue of the next one.
        revenues.add(revenues.remove(0));
        ratings.add(ratings.remove(0));
        updateRevenues(accounts, revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'Wrong outcome on update for ' + revenues);
        Test.stopTest();
    }

    @IsTest
    static void triggerAndAgentAgreeOnBulkUpdate() {
        AccountRatingBands.bands = replacedBands();
        String pattern = BULK_PREFIX + '%';
        List<Account> accounts = [SELECT Id FROM Account WHERE Name LIKE :pattern];
        Assert.areEqual(BULK_SIZE, accounts.size(), 'The setup must have inserted 200 Accounts');
        List<Decimal> cycleRevenues = new List<Decimal>{ 2000000, 500000, 100, null };
        List<String> cycleRatings = new List<String>{ 'Hot', 'Warm', 'Cold', 'Cold' };
        List<Decimal> revenues = new List<Decimal>();
        List<String> ratings = new List<String>();
        for (Integer i = 0; i < BULK_SIZE; i++) {
            revenues.add(cycleRevenues[Math.mod(i, cycleRevenues.size())]);
            ratings.add(cycleRatings[Math.mod(i, cycleRatings.size())]);
        }

        Test.startTest();
        updateRevenues(accounts, revenues);
        List<String> outcomes = readOutcomes(accounts);
        Test.stopTest();

        Assert.areEqual(agreementOn(ratings), outcomes, 'All 200 Accounts must get the Rating the agent expects');
    }

    @IsTest
    static void equalMinimumsUseLowerSortOrderInTriggerAndAgent() {
        Account_Rating_Band__mdt warmFirst = newBand('Warm', 500000, 1);
        Account_Rating_Band__mdt hotSecond = newBand('Hot', 500000, 2);
        Account_Rating_Band__mdt coldThird = newBand('Cold', 100, 3);
        Account_Rating_Band__mdt hotFourth = newBand('Hot', 100, 4);
        // The last two revenues use the lowest minimum, which is also shared by two bands.
        List<Decimal> revenues = new List<Decimal>{ 500000, 700000, null, 50 };
        List<String> ratings = new List<String>{ 'Warm', 'Warm', 'Cold', 'Cold' };

        Test.startTest();
        AccountRatingBands.bands = new List<Account_Rating_Band__mdt>{ warmFirst, hotSecond, coldThird, hotFourth };
        List<Account> accounts = insertWithRevenues(revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'The lower sort order must win a tie');

        // The order of the records must not decide a tie, on insert or on update.
        AccountRatingBands.bands = new List<Account_Rating_Band__mdt>{ hotFourth, coldThird, hotSecond, warmFirst };
        List<Account> reversed = insertWithRevenues(revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(reversed), 'The record order must not decide on insert');
        revenues.add(revenues.remove(0));
        ratings.add(ratings.remove(0));
        updateRevenues(accounts, revenues);
        Assert.areEqual(agreementOn(ratings), readOutcomes(accounts), 'The record order must not decide on update');
        Test.stopTest();
    }

    @IsTest
    static void callersHoldNoRatingRule() {
        Map<String, String> sources = new Map<String, String>();
        for (ApexClass found : [
            SELECT Name, Body
            FROM ApexClass
            WHERE Name IN ('AccountTriggerHandler', 'AgentRatingExplainer') AND NamespacePrefix = NULL
        ]) {
            sources.put(found.Name, found.Body.replaceAll('(?s)/\\*.*?\\*/', ' ').replaceAll('//[^\\n]*', ' '));
        }
        Assert.areEqual(2, sources.size(), 'The source of both callers must be readable');

        String minimum = '(Min_Annual_Revenue__c|bandMinimumRevenue)';
        Map<String, String> forbidden = new Map<String, String>{
            '\\b(Hot|Cold)\\b' => 'the Rating of a band',
            '\\d{3,}' => 'a revenue threshold',
            'Account_Rating_Band__mdt\\s*\\.\\s*(getAll|getInstance)\\b' => 'a read of the bands',
            '\\bFROM\\s+Account_Rating_Band__mdt\\b' => 'a query on the bands',
            minimum + '\\s*(<|>|==|!=)' => 'a comparison of a minimum',
            '(<|>|==|!=)=?\\s*[\\w.?]*' + minimum => 'a comparison with a minimum',
            '\\bAnnualRevenue\\s*[<>]' => 'a comparison of the revenue',
            '\\bMath\\s*\\.\\s*(max|min)\\b' => 'a choice of a minimum'
        };
        for (String name : sources.keySet()) {
            String source = sources.get(name);
            Assert.isTrue(
                Pattern.compile('(?i)\\bAccountRatingBands\\s*\\.\\s*findBand\\s*\\(').matcher(source).find(),
                name + ' must get the band from AccountRatingBands.findBand'
            );
            for (String expression : forbidden.keySet()) {
                Assert.isFalse(
                    Pattern.compile('(?i)' + expression).matcher(source).find(),
                    name + ' must not contain ' + forbidden.get(expression)
                );
            }
        }
    }

    @IsTest
    static void outputsAndSentencesAreExact() {
        Decimal atHot = 1000000;
        Decimal belowHot = 999999.99;
        Decimal negative = -500;
        String start = 'The annual revenue of the account is ';
        String atHotStart = start + atHot.format() + ', so it belongs to the band';
        String belowHotStart = start + belowHot.format() + ', so it belongs to the band';
        String blankStart = start + 'blank, so it belongs to the lowest band';
        String negativeStart =
            start + negative.format() + ', below the minimum of every band, so it belongs to the lowest band';

        // The lists below have one entry per account, in the same order.
        List<Account> accounts = new List<Account>{
            new Account(AnnualRevenue = atHot, Rating = 'Hot'),
            new Account(AnnualRevenue = atHot, Rating = 'Cold'),
            new Account(AnnualRevenue = atHot),
            new Account(AnnualRevenue = belowHot, Rating = 'Cold'),
            new Account(AnnualRevenue = belowHot, Rating = 'Hot'),
            new Account(Rating = 'Cold'),
            new Account(Rating = 'Warm'),
            new Account(AnnualRevenue = negative, Rating = 'Cold'),
            new Account(AnnualRevenue = negative, Rating = 'Hot')
        };
        List<String> expectedRatings = new List<String>{
            'Hot', 'Hot', 'Hot', 'Cold', 'Cold', 'Cold', 'Cold', 'Cold', 'Cold'
        };
        List<Decimal> minimums = new List<Decimal>{ 1000000, 1000000, 1000000, 0, 0, 0, 0, 0, 0 };
        List<Boolean> matches = new List<Boolean>{ true, false, false, true, false, true, false, true, false };
        List<String> starts = new List<String>{
            atHotStart, atHotStart, atHotStart, belowHotStart, belowHotStart,
            blankStart, blankStart, negativeStart, negativeStart
        };
        List<String> endings = new List<String>{
            'Hot, and the current Rating is Hot, which matches.',
            'Hot, but the current Rating is Cold, which does not match.',
            'Hot, but the current Rating is blank, which does not match.',
            'Cold, and the current Rating is Cold, which matches.',
            'Cold, but the current Rating is Hot, which does not match.',
            'Cold, and the current Rating is Cold, which matches.',
            'Cold, but the current Rating is Warm, which does not match.',
            'Cold, and the current Rating is Cold, which matches.',
            'Cold, but the current Rating is Hot, which does not match.'
        };

        Test.startTest();
        for (Integer i = 0; i < accounts.size(); i++) {
            AgentRatingExplainer.Response res = AgentRatingExplainer.explainAccount(accounts[i]);

            Assert.areEqual(true, res.found, 'Account ' + i + ' must be found');
            Assert.areEqual(accounts[i].Rating, res.currentRating, 'Wrong current Rating of account ' + i);
            Assert.areEqual(accounts[i].AnnualRevenue, res.annualRevenue, 'Wrong revenue of account ' + i);
            Assert.areEqual(expectedRatings[i], res.expectedRating, 'Wrong expected Rating of account ' + i);
            Assert.areEqual(minimums[i], res.bandMinimumRevenue, 'Wrong minimum of account ' + i);
            Assert.areEqual(matches[i], res.matchesRule, 'Wrong comparison of account ' + i);
            // The returned minimum is formatted, so that its scale cannot change the text.
            Assert.areEqual(
                starts[i] +
                    ' with a minimum of ' + res.bandMinimumRevenue.format() +
                    ' and an expected Rating of ' + endings[i],
                res.explanation,
                'The sentence of account ' + i + ' must not change'
            );
        }
        Test.stopTest();
    }

    @IsTest
    static void bandHelpTextsAreExact() {
        String ratingHelp =
            'The Rating saved on every Account in this band when the Account is inserted or updated, ' +
            'written exactly as in the Account Rating picklist. A change applies at once, without a deploy; ' +
            'Accounts already saved change only when they are next saved.';
        String minimumHelp =
            'The lowest annual revenue that belongs to this band. An account with exactly this revenue is in ' +
            'the band. A change applies at once to every Account saved afterwards, without a deploy.';

        Assert.areEqual(
            ratingHelp,
            Account_Rating_Band__mdt.Rating__c.getDescribe().getInlineHelpText(),
            'The help text of Rating__c must say that the band sets the saved Rating'
        );
        Assert.areEqual(
            minimumHelp,
            Account_Rating_Band__mdt.Min_Annual_Revenue__c.getDescribe().getInlineHelpText(),
            'The help text of Min_Annual_Revenue__c must say when a change applies'
        );
    }

    @IsTest
    static void taskTestCommentsAreCurrent() {
        List<ApexClass> classes = [
            SELECT Name, Body
            FROM ApexClass
            WHERE
                Name IN ('AgentCreateFollowupTaskTest', 'AccountAssistantUserPermissionTest')
                AND NamespacePrefix = NULL
        ];
        Assert.areEqual(2, classes.size(), 'The source of both test classes must be readable');

        for (ApexClass found : classes) {
            // A line wrap in a comment, with its asterisk, must not hide the sentence.
            String source = found.Body.replaceAll('[\\s*]+', ' ');
            Assert.isFalse(
                source.containsIgnoreCase('AccountTrigger creates Tasks in a future method'),
                found.Name + ' must not say that AccountTrigger creates Tasks'
            );
        }
    }

    @IsTest
    static void configuredBandsAreUnchanged() {
        Decimal hotMinimum = 1000000;
        Decimal coldMinimum = 0;

        Map<String, Account_Rating_Band__mdt> configured = Account_Rating_Band__mdt.getAll();

        Assert.areEqual(new Set<String>{ 'Hot', 'Cold' }, configured.keySet(), 'There must be exactly two bands');
        Assert.areEqual('Hot', configured.get('Hot').Rating__c, 'Wrong Rating of the Hot band');
        Assert.areEqual(hotMinimum, configured.get('Hot').Min_Annual_Revenue__c, 'Wrong minimum of the Hot band');
        Assert.areEqual('Cold', configured.get('Cold').Rating__c, 'Wrong Rating of the Cold band');
        Assert.areEqual(coldMinimum, configured.get('Cold').Min_Annual_Revenue__c, 'Wrong minimum of the Cold band');
    }

    /**
     * Inserts one Account per revenue.
     * @param revenues Annual revenues; may contain null
     * @return The inserted Accounts, in the same order
     */
    private static List<Account> insertWithRevenues(List<Decimal> revenues) {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < revenues.size(); i++) {
            accounts.add(new Account(Name = 'Bands Agreement ' + i, AnnualRevenue = revenues[i]));
        }
        Database.insert(accounts, allowDuplicates());
        return accounts;
    }

    /**
     * Saves a new revenue on each Account, without touching its Rating.
     * @param accounts Saved Accounts
     * @param revenues New revenue of each Account, in the same order
     */
    private static void updateRevenues(List<Account> accounts, List<Decimal> revenues) {
        List<Account> changes = new List<Account>();
        for (Integer i = 0; i < accounts.size(); i++) {
            changes.add(new Account(Id = accounts[i].Id, AnnualRevenue = revenues[i]));
        }
        Database.update(changes, allowDuplicates());
    }

    /**
     * Reads what the trigger saved on each Account and what the agent says about it.
     * @param accounts Saved Accounts
     * @return One text per Account, in the same order and in the format of agreementOn
     */
    private static List<String> readOutcomes(List<Account> accounts) {
        Map<Id, Account> saved = new Map<Id, Account>([SELECT Rating FROM Account WHERE Id IN :accounts]);
        List<AgentRatingExplainer.Request> requests = new List<AgentRatingExplainer.Request>();
        for (Account acc : accounts) {
            AgentRatingExplainer.Request req = new AgentRatingExplainer.Request();
            req.accountId = acc.Id;
            requests.add(req);
        }
        List<AgentRatingExplainer.Response> responses = AgentRatingExplainer.explain(requests);

        List<String> outcomes = new List<String>();
        for (Integer i = 0; i < accounts.size(); i++) {
            outcomes.add(
                'saved ' + saved.get(accounts[i].Id).Rating +
                ', expected ' + responses[i].expectedRating +
                ', matches ' + responses[i].matchesRule
            );
        }
        return outcomes;
    }

    /**
     * Writes the outcomes of Accounts on which the trigger and the agent agree.
     * @param ratings Rating each Account must have
     * @return One text per Rating, in the same order and in the format of readOutcomes
     */
    private static List<String> agreementOn(List<String> ratings) {
        List<String> outcomes = new List<String>();
        for (String rating : ratings) {
            outcomes.add('saved ' + rating + ', expected ' + rating + ', matches true');
        }
        return outcomes;
    }

    /**
     * Builds bands that differ from the configured ones, with a lowest minimum above zero.
     * @return Hot from 2,000,000, Warm from 500,000 and Cold from 100, not in order
     */
    private static List<Account_Rating_Band__mdt> replacedBands() {
        return new List<Account_Rating_Band__mdt>{
            newBand('Warm', 500000, 2),
            newBand('Cold', 100, 3),
            newBand('Hot', 2000000, 1)
        };
    }

    private static Account_Rating_Band__mdt newBand(String rating, Decimal minimum, Integer sortOrder) {
        return new Account_Rating_Band__mdt(
            Rating__c = rating,
            Min_Annual_Revenue__c = minimum,
            Sort_Order__c = sortOrder
        );
    }

    /**
     * Lets Accounts be saved even when a duplicate rule of the org would warn.
     * @return Options for an all-or-none save
     */
    private static Database.DMLOptions allowDuplicates() {
        Database.DMLOptions options = new Database.DMLOptions();
        options.DuplicateRuleHeader.allowSave = true;
        options.optAllOrNone = true;
        return options;
    }
}
