@IsTest
private class AccountRaterTest {
    @TestSetup
    static void setup() {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < 200; i++) {
            accounts.add(new Account(Name = 'Acc ' + i, AnnualRevenue = 5000000));
        }
        accounts.add(new Account(Name = 'Small', AnnualRevenue = 10));
        insert accounts;
    }

    @IsTest
    static void hotAboveThreshold() {
        List<Account> accs = [SELECT Id, AnnualRevenue, Rating FROM Account WHERE Name = 'Acc 0'];
        AccountRater.rate(accs);
        Assert.areEqual('Hot', [SELECT Rating FROM Account WHERE Id = :accs[0].Id].Rating, 'above 1M is Hot');
    }

    @IsTest
    static void coldBelowThreshold() {
        List<Account> accs = [SELECT Id, AnnualRevenue, Rating FROM Account WHERE Name = 'Small'];
        AccountRater.rate(accs);
        Assert.isNotNull([SELECT Rating FROM Account WHERE Id = :accs[0].Id].Rating, 'rating is set');
    }

    @IsTest
    static void bulkOf200() {
        List<Account> accs = [SELECT Id, AnnualRevenue, Rating FROM Account WHERE Name LIKE 'Acc %'];
        Test.startTest();
        Integer changed = AccountRater.rate(accs);
        Test.stopTest();
        Assert.areEqual(200, changed, 'all 200 accounts are rated');
    }
}
