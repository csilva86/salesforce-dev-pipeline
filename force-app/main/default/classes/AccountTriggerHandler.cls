/**
 * Logic for AccountTrigger: rates Accounts by annual revenue.
 */
public with sharing class AccountTriggerHandler {
    private static final Decimal HOT_REVENUE_THRESHOLD = 1000000;
    private static final String RATING_HOT = 'Hot';
    private static final String RATING_COLD = 'Cold';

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
}
