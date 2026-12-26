/**
 * Chooses the revenue band of an account. This is the only code that reads
 * Account_Rating_Band__mdt or compares its minimums, so the Rating saved by the
 * trigger is the one the agent explains.
 */
public with sharing class AccountRatingBands {
    /** Bands of the org, read without a query. Tests replace them. */
    @TestVisible
    private static List<Account_Rating_Band__mdt> bands = Account_Rating_Band__mdt.getAll().values();

    /**
     * Finds the band with the highest minimum at or below the revenue. Blank
     * revenue, or revenue below every minimum, belongs to the lowest band. On
     * equal minimums the lower sort order wins.
     * @param revenue Annual revenue; may be null
     * @return The band; null when none is configured
     */
    public static Account_Rating_Band__mdt findBand(Decimal revenue) {
        if (bands.isEmpty()) {
            return null;
        }
        Decimal lowest = lowestMinimum();
        Decimal effectiveRevenue = revenue == null ? lowest : Math.max(revenue, lowest);

        Account_Rating_Band__mdt best;
        for (Account_Rating_Band__mdt band : bands) {
            if (band.Min_Annual_Revenue__c <= effectiveRevenue && (best == null || ranksAbove(band, best))) {
                best = band;
            }
        }
        return best;
    }

    /**
     * Tells whether the revenue is too low for any band, so that the lowest band
     * applies only because there is no other.
     * @param revenue Annual revenue; may be null
     * @return True when below every minimum; false for blank revenue or no bands
     */
    public static Boolean isBelowEveryMinimum(Decimal revenue) {
        return revenue != null && !bands.isEmpty() && revenue < lowestMinimum();
    }

    /**
     * Finds the smallest minimum revenue. There must be at least one band.
     * @return Minimum revenue of the lowest band
     */
    private static Decimal lowestMinimum() {
        Decimal lowest = bands[0].Min_Annual_Revenue__c;
        for (Account_Rating_Band__mdt band : bands) {
            lowest = Math.min(lowest, band.Min_Annual_Revenue__c);
        }
        return lowest;
    }

    /**
     * Compares two bands: the higher minimum wins, then the lower sort order.
     * @param candidate Band to test
     * @param current Best band so far
     * @return True when the candidate should replace the current band
     */
    private static Boolean ranksAbove(Account_Rating_Band__mdt candidate, Account_Rating_Band__mdt current) {
        if (candidate.Min_Annual_Revenue__c == current.Min_Annual_Revenue__c) {
            return candidate.Sort_Order__c < current.Sort_Order__c;
        }
        return candidate.Min_Annual_Revenue__c > current.Min_Annual_Revenue__c;
    }
}
