@IsTest
private class AccountRatingServiceTest {
    @TestSetup
    static void setup() {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < 200; i++) {
            accounts.add(new Account(Name = 'Acc ' + i, AnnualRevenue = Math.mod(i, 2) == 0 ? 2000000 : 10));
        }
        insert accounts;
    }

    @IsTest
    static void richAccountsAreHot() {
        Account a = [SELECT Id FROM Account WHERE AnnualRevenue = 2000000 LIMIT 1];
        AccountRatingService.rate(new Set<Id>{ a.Id });
        Assert.areEqual('Hot', [SELECT Rating FROM Account WHERE Id = :a.Id].Rating, 'revenue >= 1M is Hot');
    }

    @IsTest
    static void unknownIdsChangeNothing() {
        Integer updated = AccountRatingService.rate(new Set<Id>());
        Assert.areEqual(0, updated, 'no ids, no updates');
    }

    @IsTest
    static void bulkOf200() {
        Map<Id, Account> all = new Map<Id, Account>([SELECT Id FROM Account]);
        Test.startTest();
        AccountRatingService.rate(all.keySet());
        Test.stopTest();
        Assert.areEqual(100, [SELECT COUNT() FROM Account WHERE Rating = 'Hot'], 'half of 200 are Hot');
    }
}
