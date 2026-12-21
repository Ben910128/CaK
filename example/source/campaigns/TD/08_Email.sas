data _null_;
    set wrk.clean;
    file "email_&channel..txt";
    put cust_id;
run;
